"""Run named steps on a copy of the network, in a separate process.

A run is a list of steps. Each step continues with the network that the step before
it left, and has its own status and result. Steps that are `apart` do not: each of them
starts with the input, and the next one also runs if it fails. A `whole_plan` decides
by itself how its steps depend on each other.
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pypsa
from pydantic import ConfigDict

from gridduet.core import parts
from gridduet.core.grid import Json

Actor = Literal["human", "agent"]
RunKind = Literal["optimization", "sensitivity", "workflow"]
INPUT = "input.nc"
PLAN = "plan.json"
OUTCOMES = "gridduet_limits"
"""Where a network with results keeps how much of each limit it has used."""
ALWAYS_SENT = ConfigDict(json_schema_serialization_defaults_required=True)


@dataclass(frozen=True)
class StepPlan:
    """What to run: the name of a registered step and its options."""

    kind: str
    name: str
    options: dict[str, Any] = field(default_factory=dict)
    apart: bool = False


@dataclass
class Step:
    __pydantic_config__ = ALWAYS_SENT
    name: str
    status: Literal["waiting", "running", "solved", "failed", "cancelled"] = "waiting"
    message: str = ""


@dataclass
class Run:
    __pydantic_config__ = ALWAYS_SENT
    id: int
    actor: Actor
    state_id: int
    started: str
    steps: list[Step]
    status: Literal["queued", "running", "solved", "failed", "cancelled"] = "running"
    message: str = "Optimization is running."
    finished: str | None = None
    kind: RunKind = "optimization"
    batch: int | None = None
    """The `id` of the sensitivity or the workflow that it is for."""


def tell_run(_: Any, run: Json) -> Json:
    """For the agent. A single step says the same as the run."""
    kept = ["kind", "status", "message"] + ["steps"] * (len(run["steps"]) > 1)
    return {key: run[key] for key in kept}


class StepFailed(Exception):
    """A step without a usable result, with a message for the user."""


StepFunction = Callable[..., str]
STEPS: dict[str, StepFunction] = {}


def step(kind: str) -> Callable[[StepFunction], StepFunction]:
    """Register a function that changes the given network and returns a message."""

    def register(fn: StepFunction) -> StepFunction:
        STEPS[kind] = fn
        return fn

    return register


@dataclass(frozen=True)
class StepDone:
    """What came of a step in a plan that runs as a whole. Only a solved one has `n`."""

    status: Literal["solved", "failed", "cancelled"]
    message: str
    n: pypsa.Network | None = None


PlanFunction = Callable[
    [pypsa.Network, list[dict[str, Any]], Callable[[int], None]], Iterator[StepDone]
]
"""Gets the network, the options of all steps, and what to call when one starts."""
PLANS: dict[str, PlanFunction] = {}


def whole_plan(kind: str) -> Callable[[PlanFunction], PlanFunction]:
    """Register a function that runs all steps of a plan, which depend on each other."""

    def register(fn: PlanFunction) -> PlanFunction:
        PLANS[kind] = fn
        return fn

    return register


@dataclass(frozen=True)
class Event:
    """A step that started or ended. `file` holds the network if it was solved."""

    step: int
    status: Literal["running", "solved", "failed", "cancelled"]
    message: str = ""
    file: str | None = None


class RunProcess:
    """The process of one run, seen from the application.

    It starts with the first event that someone waits for, because a large network takes
    a while to write. That needs no lock, as it is about a copy.
    """

    def __init__(self, network: pypsa.Network, plan: list[StepPlan]) -> None:
        self._folder = tempfile.TemporaryDirectory(prefix="gridduet-run-")
        self.folder = Path(self._folder.name)
        self._network: pypsa.Network | None = parts.copy_network(network)
        self._plan = plan
        self._process: subprocess.Popen[str] | None = None
        self._is_killed = False
        self._starting = threading.Lock()

    def start(self) -> None:
        """Write the input and start, unless it was killed before."""
        if self._network is None or self._is_killed:
            return
        with parts.FILES:
            # It can have waited for another file, and was cancelled meanwhile.
            if self._is_killed:
                return
            parts.save(self._network, self.folder / INPUT, compress=False)
        self._network = None
        steps = [vars(planned) for planned in self._plan]
        (self.folder / PLAN).write_text(json.dumps(steps))
        with self._starting, (self.folder / "output.txt").open("w") as output:
            if self._is_killed:
                return
            self._process = subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-m",
                    "gridduet.worker",
                    str(self.folder),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=output,
                text=True,
                # Some solvers are programs of their own. The group ends them too.
                start_new_session=True,
            )

    def events(self) -> Iterator[Event]:
        """Yield what happens until the process ends."""
        self.start()
        if self._process is None:
            return
        assert self._process.stdout is not None
        for line in self._process.stdout:
            yield Event(**json.loads(line))
        self._process.wait()

    def output(self) -> str:
        file = self.folder / "output.txt"
        return file.read_text(errors="replace") if file.exists() else ""

    def last_output(self) -> str:
        return (self.output().strip().splitlines() or ["no output"])[-1]

    def kill(self) -> None:
        with self._starting:
            self._is_killed = True
        if self._process is not None and self._process.poll() is None:
            with suppress(ProcessLookupError):
                os.killpg(self._process.pid, signal.SIGKILL)

    def clean_up(self) -> None:
        self._folder.cleanup()
