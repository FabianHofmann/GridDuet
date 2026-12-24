"""Run named steps on a copy of the network, in a separate process.

A run is a list of steps. Each step continues with the network that the step before
it left, and has its own status and result.
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pypsa
from pydantic import ConfigDict

Actor = Literal["human", "agent"]
INPUT = "input.nc"
PLAN = "plan.json"
ALWAYS_SENT = ConfigDict(json_schema_serialization_defaults_required=True)


@dataclass(frozen=True)
class StepPlan:
    """What to run: the name of a registered step and its options."""

    kind: str
    name: str
    options: dict[str, Any] = field(default_factory=dict)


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
    status: Literal["running", "solved", "failed", "cancelled"] = "running"
    message: str = "Optimization is running."
    finished: str | None = None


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
class Event:
    """A step that started or ended. `file` holds the network if it was solved."""

    step: int
    status: Literal["running", "solved", "failed"]
    message: str = ""
    file: str | None = None


class RunProcess:
    """The process of one run, seen from the application."""

    def __init__(self, network: pypsa.Network, plan: list[StepPlan]) -> None:
        self._folder = tempfile.TemporaryDirectory(prefix="pypsa-gui-run-")
        self.folder = Path(self._folder.name)
        network.export_to_netcdf(self.folder / INPUT)
        steps = [vars(planned) for planned in plan]
        (self.folder / PLAN).write_text(json.dumps(steps))
        with (self.folder / "output.txt").open("w") as output:
            self._process = subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-m",
                    "pypsa_gui.worker",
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
        assert self._process.stdout is not None
        for line in self._process.stdout:
            yield Event(**json.loads(line))
        self._process.wait()

    def output(self) -> str:
        return (self.folder / "output.txt").read_text(errors="replace")

    def last_output(self) -> str:
        return (self.output().strip().splitlines() or ["no output"])[-1]

    def kill(self) -> None:
        if self._process.poll() is None:
            with suppress(ProcessLookupError):
                os.killpg(self._process.pid, signal.SIGKILL)

    def clean_up(self) -> None:
        self._folder.cleanup()
