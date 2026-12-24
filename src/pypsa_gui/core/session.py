"""The one shared state: network, selection, undo steps, runs and log."""

import threading
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from typing import Literal, TypedDict

import pypsa

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.example import build_example
from pypsa_gui.core.grid import ActionError, Amount, Json
from pypsa_gui.core.panels import PanelName
from pypsa_gui.core.proposal import Decision, Proposal, ProposalInfo
from pypsa_gui.core.runs import Actor, Event, Run, RunProcess, Step, StepPlan

UNDO_STEPS = 50
LOG_ENTRIES = 1000

Outcome = Literal["done", "proposed", "waiting", "denied", "failed"]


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


class Selected(TypedDict):
    type: ComponentType
    name: str


class Snapshots(TypedDict):
    count: int
    first: str
    last: str


class NetworkInfo(TypedDict):
    id: int
    """Changes when another network is opened, but not when this one is edited."""
    name: str
    path: str | None
    unsaved_changes: bool
    counts: dict[ComponentType, int]
    other_components: dict[str, int]
    snapshots: Snapshots


class ResultsInfo(TypedDict):
    id: int
    """Changes with each run and each opened network, but not when one is edited."""
    objective: Amount
    outdated: bool


class Opened(TypedDict):
    """What the agent has opened for the human."""

    id: int
    """Changes each time."""
    panel: PanelName
    type: ComponentType | None
    bus: str | None
    snapshot: int | None


class SessionState(TypedDict):
    state_id: int
    network: NetworkInfo
    workspace: str
    selection: list[Selected]
    optimization: Run | None
    results: ResultsInfo | None
    waiting_for_confirmation: list[Pending]
    preview: bool
    """The changes of the agent wait as a proposal until the human applies them."""
    proposal: ProposalInfo | None
    opened: Opened | None
    next_undo: str | None
    next_redo: str | None
    log: list[LogEntry]


@dataclass
class UndoStep:
    summary: str
    state_id: int
    network: pypsa.Network
    needs_confirmation: bool = False
    """An agent may not repeat it without the human either."""


@dataclass
class Session:
    workspace: Path
    network: pypsa.Network = field(default_factory=build_example)
    actor: Actor = "human"
    path: str | None = None
    selection: list[Selected] = field(default_factory=list)
    undo_steps: deque[UndoStep] = field(
        default_factory=lambda: deque(maxlen=UNDO_STEPS)
    )
    redo_steps: list[UndoStep] = field(default_factory=list)
    log: deque[LogEntry] = field(default_factory=lambda: deque(maxlen=LOG_ENTRIES))
    pending: dict[str, Pending] = field(default_factory=dict)
    preview: bool = False
    proposal: Proposal | None = None
    decision: Decision | None = None
    """The last one about a proposal."""
    opened: Opened | None = None
    run: Run | None = None
    results: pypsa.Network | None = None
    results_state_id: int | None = None
    results_id: int = 0
    step_results: dict[str, pypsa.Network] = field(default_factory=dict)
    network_id: int = 0
    state_id: int = 0
    saved_state_id: int = 0
    lock: threading.RLock = field(default_factory=threading.RLock)
    listeners: list[Callable[[], None]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.workspace = self.workspace.resolve()
        self._state_ids = count(1)
        self._log_ids = count(1)
        self._run_ids = count(1)
        self._proposal_ids = count(1)
        self._process: RunProcess | None = None
        self._solver_log = ""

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

    def start_proposal(self) -> Proposal:
        self.proposal = Proposal(
            next(self._proposal_ids), self.state_id, self.network.copy(), self.state_id
        )
        return self.proposal

    def decide(self, applied: bool) -> Proposal:
        """End the proposal. The caller puts its network in place."""
        proposal = self.proposal
        if proposal is None:
            raise ActionError("The agent proposes no changes.")
        self.decision = Decision(proposal.id, applied, proposal.then, proposal.dropped)
        self.proposal = None
        return proposal

    @contextmanager
    def on_draft(self, proposal: Proposal) -> Iterator[None]:
        """Let actions work on the network of a proposal. Needs the lock."""
        real = self.network, self.state_id
        self.network, self.state_id = proposal.network, proposal.state_id
        try:
            yield
        finally:
            proposal.network, proposal.state_id = self.network, self.state_id
            self.network, self.state_id = real

    def replace_network(self, network: pypsa.Network, path: str | None) -> None:
        self.results = network if network.is_solved else None
        self.network = network.copy() if network.is_solved else network
        if self.results is not None:
            grid.drop_results(self.network)
        self.network_id += 1
        self.results_id += 1
        self.mark_changed()
        self.saved_state_id = self.state_id
        self.results_state_id = self.state_id if self.results is not None else None
        self.path = path
        self.selection = []
        if self.proposal is not None:
            self.decide(False)
        self.undo_steps.clear()
        self.redo_steps.clear()
        self.stop_run()
        self.run = None
        self.step_results = {}
        self._solver_log = ""

    def file(self, path: str, suffix: str = ".nc") -> Path:
        target = (self.workspace / path).resolve()
        if not target.is_relative_to(self.workspace):
            raise ActionError("The file must be inside the workspace folder.")
        if target.suffix != suffix:
            raise ActionError(f"The file name must end in '{suffix}'.")
        return target

    def start_run(self, plan: list[StepPlan]) -> Run:
        if self.run is not None and self.run.status == "running":
            raise ActionError("An optimization is running already.")
        self._process = RunProcess(self.network, plan)
        steps = [Step(planned.name) for planned in plan]
        self.run = Run(next(self._run_ids), self.actor, self.state_id, now(), steps)
        self.step_results = {}
        threading.Thread(
            target=self._follow_run, args=(self.run, self._process), daemon=True
        ).start()
        return self.run

    def cancel_run(self) -> None:
        if self.run is None or self.run.status != "running":
            raise ActionError("No optimization is running.")
        for step in self.run.steps:
            if step.status == "running":
                step.status, step.message = "cancelled", "Cancelled."
        self.run.status, self.run.message = "cancelled", "Optimization cancelled."
        self.run.finished = now()
        self.stop_run()

    def solver_log(self) -> str:
        """What the solver has printed in the last run, also while it runs."""
        return self._process.output() if self._process else self._solver_log

    def stop_run(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._solver_log = self._process.output()
            self._process = None

    def _follow_run(self, run: Run, process: RunProcess) -> None:
        problem = None
        try:
            try:
                for event in process.events():
                    with self.lock:
                        if not self._is_running(run):
                            return
                        self._apply(event, run, process.folder)
                    self.publish()
            except Exception as error:
                process.kill()
                problem = f"{type(error).__name__}: {error}"
            with self.lock:
                if not self._is_running(run):
                    return
                self._solver_log = process.output()
                self._process = None
                self._end_run(run, problem or process.last_output())
            self.publish()
        finally:
            process.clean_up()

    def _is_running(self, run: Run) -> bool:
        """False once the run was cancelled, or another network was opened."""
        return self.run is run and run.status == "running"

    def _apply(self, event: Event, run: Run, folder: Path) -> None:
        step = run.steps[event.step]
        step.status, step.message = event.status, event.message
        if event.file is None:
            return
        try:
            result = pypsa.Network(folder / event.file)
        except Exception as error:
            step.status, step.message = "failed", f"Cannot read the results: {error}"
            return
        self.step_results[step.name] = self.results = result
        self.results_state_id = run.state_id
        self.results_id += 1

    def _end_run(self, run: Run, last_output: str) -> None:
        unfinished = [step for step in run.steps if step.status != "solved"]
        if not unfinished:
            run.status, run.message = "solved", run.steps[-1].message
        else:
            step = unfinished[0]
            if step.status != "failed":
                step.status = "failed"
                step.message = f"The solver process failed: {last_output}"
            run.status, run.message = "failed", step.message
        run.finished = now()
        self.actor = run.actor
        self.record("optimize", "done" if not unfinished else "failed", run.message)

    def summary(self, log_limit: int) -> SessionState:
        n = self.network
        others = {
            c.name: len(c.static)
            for c in n.components
            if len(c.static)
            and c.name not in CATALOGUE
            and c.name not in {"LineType", "TransformerType", "SubNetwork"}
        }
        return {
            "state_id": self.state_id,
            "network": {
                "id": self.network_id,
                "name": n.name,
                "path": self.path,
                "unsaved_changes": self.dirty,
                "counts": {t: len(grid.components(n, t).static) for t in CATALOGUE},
                "other_components": others,
                "snapshots": {
                    "count": len(n.snapshots),
                    "first": str(n.snapshots[0]),
                    "last": str(n.snapshots[-1]),
                },
            },
            "workspace": str(self.workspace),
            "selection": self.selection,
            "optimization": self.run,
            "results": None
            if self.results is None
            else {
                "id": self.results_id,
                "objective": grid.to_json(self.results.objective),
                "outdated": self.results_outdated,
            },
            "waiting_for_confirmation": list(self.pending.values()),
            "preview": self.preview,
            "proposal": self.proposal.info() if self.proposal else None,
            "opened": self.opened,
            "next_undo": self.undo_steps[-1].summary if self.undo_steps else None,
            "next_redo": self.redo_steps[-1].summary if self.redo_steps else None,
            "log": list(self.log)[-log_limit:] if log_limit else [],
        }
