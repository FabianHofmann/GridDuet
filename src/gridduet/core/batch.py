"""Several runs of one network that belong together, and whose results are cases.

A sensitivity and a workflow are both one. Their results are kept beside the network.
"""

from dataclasses import dataclass, replace
from typing import Any, ClassVar, Literal, TypedDict
from uuid import uuid4

import pypsa

from gridduet.core.grid import Json
from gridduet.core.runs import RunKind, Step, StepPlan

PROCESS = uuid4().hex
"""Tells the ids of this process from those of others."""


class BatchRun(TypedDict):
    name: str
    """It says which run to show, see show_cases."""
    status: Literal["waiting", "running", "solved", "failed", "cancelled"]
    message: str


class BatchInfo(TypedDict):
    id: int
    title: str
    now: str | None
    """The run with the inputs that the network had when they were started. Its results
    became those of the network."""
    is_apart: bool
    """The network has results of its own, which are those of no run."""
    outdated: bool
    """What was run has changed since."""


@dataclass
class OneRun:
    name: str
    step: Step
    solved: pypsa.Network | None = None
    solved_at: str | None = None
    carried_state_id: int | None = None
    """The state whose shapes and labels its results have."""

    def info(self) -> BatchRun:
        step = self.step
        return {"name": self.name, "status": step.status, "message": step.message}


@dataclass(kw_only=True)
class Batch:
    kind: ClassVar[RunKind]
    action: ClassVar[str]
    """The one that starts it, for the log."""

    id: int
    title: str
    state_id: int
    runs: list[OneRun]
    now: str | None = None
    run_key: str | None = None
    """Of the run `now`, whose results the network got, too."""
    origin: str | None = None
    """The `results_key` that it had in the file that it is from."""
    before: "Batch | None" = None
    """Only while it waits: the one to go back to if it never starts."""

    @property
    def label(self) -> str:
        """What the message of its run starts with."""
        return self.title

    @property
    def key(self) -> str:
        """Tells what it runs from what others do with the same network."""
        return self.title

    @property
    def results_key(self) -> str:
        """Tells its inputs from others, also in another session."""
        return self.origin or f"{PROCESS[:12]} {self.state_id}"

    @property
    def solved(self) -> dict[str, pypsa.Network]:
        return {run.name: run.solved for run in self.runs if run.solved is not None}

    def follow(self, n: pypsa.Network) -> None:
        """Describe it as the network is now, which can change while it waits."""

    def rename(self, type_: str, old: str, new: str) -> None:
        """A component has another name, and it has not started yet."""

    def start(self, n: pypsa.Network, plan: list[StepPlan]) -> list[StepPlan]:
        """The steps for the network as it is now. Raises if they do not fit it."""
        return plan

    def is_changed(self, notes: Json) -> bool:
        """Whether something beside the network says to run something else now."""
        return False

    @property
    def what(self) -> Any:
        """What it runs, as far as `rename` changes it."""
        return None

    @what.setter
    def what(self, what: Any) -> None:
        """Go back to what it was before a rename."""


def with_options(plan: list[StepPlan], **options: Any) -> list[StepPlan]:
    return [replace(step, options={**step.options, **options}) for step in plan]
