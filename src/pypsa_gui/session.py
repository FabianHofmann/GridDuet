"""The one shared state: network, selection, undo steps, runs and log."""

import json
import subprocess
import sys
import tempfile
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from typing import Literal

import pypsa

from pypsa_gui import grid
from pypsa_gui.example import build_example
from pypsa_gui.grid import ActionError, Json

UNDO_STEPS = 50
LOG_ENTRIES = 1000

Actor = Literal["human", "agent"]
Outcome = Literal["done", "waiting", "denied", "failed"]


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class LogEntry:
    id: int
    time: str
    actor: Actor
    action: str
    outcome: Outcome
    summary: str


@dataclass
class Pending:
    id: str
    time: str
    actor: Actor
    action: str
    arguments: Json
    reason: str


@dataclass
class Run:
    id: int
    actor: Actor
    state_id: int
    started: str
    status: Literal["running", "solved", "failed"] = "running"
    message: str = "Optimization is running."
    finished: str | None = None


@dataclass
class UndoStep:
    summary: str
    state_id: int
    network: pypsa.Network


@dataclass
class Session:
    workspace: Path
    network: pypsa.Network = field(default_factory=build_example)
    actor: Actor = "human"
    path: str | None = None
    selection: list[Json] = field(default_factory=list)
    undo_steps: deque[UndoStep] = field(
        default_factory=lambda: deque(maxlen=UNDO_STEPS)
    )
    log: deque[LogEntry] = field(default_factory=lambda: deque(maxlen=LOG_ENTRIES))
    pending: dict[str, Pending] = field(default_factory=dict)
    run: Run | None = None
    results: pypsa.Network | None = None
    results_state_id: int | None = None
    state_id: int = 0
    saved_state_id: int = 0
    lock: threading.RLock = field(default_factory=threading.RLock)
    listeners: list[Callable[[], None]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.workspace = self.workspace.resolve()
        self._state_ids = count(1)
        self._log_ids = count(1)
        self._run_ids = count(1)
        self._process: subprocess.Popen[str] | None = None

    @property
    def dirty(self) -> bool:
        return self.state_id != self.saved_state_id

    @property
    def results_outdated(self) -> bool:
        return self.results_state_id != self.state_id

    def record(self, action: str, outcome: Outcome, summary: str) -> None:
        entry = LogEntry(
            next(self._log_ids), now(), self.actor, action, outcome, summary
        )
        self.log.append(entry)

    def publish(self) -> None:
        for listener in list(self.listeners):
            listener()

    def mark_changed(self) -> None:
        self.state_id = next(self._state_ids)

    def prune_selection(self) -> None:
        self.selection = [
            ref
            for ref in self.selection
            if ref["name"] in grid.components(self.network, ref["type"]).static.index
        ]

    def replace_network(self, network: pypsa.Network, path: str | None) -> None:
        self.results = network if network.is_solved else None
        self.network = network.copy() if network.is_solved else network
        if self.results is not None:
            grid.drop_results(self.network)
        self.mark_changed()
        self.saved_state_id = self.state_id
        self.results_state_id = self.state_id if self.results is not None else None
        self.path = path
        self.selection = []
        self.undo_steps.clear()
        self.stop_run()
        self.run = None

    def file(self, path: str) -> Path:
        target = (self.workspace / path).resolve()
        if not target.is_relative_to(self.workspace):
            raise ActionError("The file must be inside the workspace folder.")
        if target.suffix != ".nc":
            raise ActionError("The file name must end in '.nc'.")
        return target

    def start_run(self) -> Run:
        if self.run is not None and self.run.status == "running":
            raise ActionError("An optimization is running already.")
        folder = tempfile.TemporaryDirectory(prefix="pypsa-gui-run-")
        self.network.export_to_netcdf(Path(folder.name) / "input.nc")
        self._process = subprocess.Popen(
            [sys.executable, "-I", "-m", "pypsa_gui.solver", folder.name],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.run = Run(next(self._run_ids), self.actor, self.state_id, now())
        threading.Thread(
            target=self._wait_for_run,
            args=(self.run, self._process, folder),
            daemon=True,
        ).start()
        return self.run

    def stop_run(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process = None

    def _wait_for_run(
        self,
        run: Run,
        process: "subprocess.Popen[str]",
        folder: "tempfile.TemporaryDirectory[str]",
    ) -> None:
        output, _ = process.communicate()
        with folder, self.lock:
            if self.run is not run:
                return
            self._process = None
            try:
                self._finish_run(run, Path(folder.name), output)
            except Exception as error:
                run.status, run.message = "failed", f"Cannot read the results: {error}"
            run.finished = now()
            self.actor = run.actor
            outcome: Outcome = "done" if run.status == "solved" else "failed"
            self.record("optimize", outcome, run.message)
        self.publish()

    def _finish_run(self, run: Run, folder: Path, output: str) -> None:
        result_file = folder / "result.json"
        if not result_file.exists():
            last = output.strip().splitlines()[-1:] or ["no output"]
            run.status, run.message = "failed", f"The solver process failed: {last[0]}"
            return
        result = json.loads(result_file.read_text())
        if not result["solved"]:
            run.status, run.message = "failed", f"No solution: {result['condition']}."
            return
        self.results = pypsa.Network(folder / "output.nc")
        self.results_state_id = run.state_id
        run.status = "solved"
        run.message = f"Solved. Objective: {self.results.objective:,.2f}"

    def summary(self, log_limit: int) -> Json:
        n = self.network
        others = {
            c.name: len(c.static)
            for c in n.components
            if len(c.static)
            and c.name not in grid.LIST_NAMES
            and c.name not in {"Carrier", "LineType", "TransformerType", "SubNetwork"}
        }
        return {
            "state_id": self.state_id,
            "network": {
                "name": n.name,
                "path": self.path,
                "unsaved_changes": self.dirty,
                "counts": {
                    t: len(grid.components(n, t).static) for t in grid.LIST_NAMES
                },
                "other_components": others,
                "snapshots": {
                    "count": len(n.snapshots),
                    "first": str(n.snapshots[0]),
                    "last": str(n.snapshots[-1]),
                },
            },
            "workspace": str(self.workspace),
            "selection": self.selection,
            "optimization": asdict(self.run) if self.run else None,
            "results": None
            if self.results is None
            else {
                "objective": grid.to_json(self.results.objective),
                "outdated": self.results_outdated,
            },
            "waiting_for_confirmation": [asdict(p) for p in self.pending.values()],
            "next_undo": self.undo_steps[-1].summary if self.undo_steps else None,
            "log": [asdict(e) for e in list(self.log)[-log_limit:]]
            if log_limit
            else [],
        }
