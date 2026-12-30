"""The workflow of a network: a chain of optimizations and power flows.

Its recipe is a note beside the network. The package `pypsa_workflows` reads and runs
it.
"""

from dataclasses import dataclass
from typing import Any, TypedDict

import pypsa

from gridduet.core import settings
from gridduet.core.batch import Batch, BatchInfo, BatchRun
from gridduet.core.grid import ActionError, Json
from gridduet.core.runs import StepPlan
from gridduet.core.selection import rename_in
from gridduet.core.settings import Settings
from pypsa_workflows import Stage, Workflow

NOTE = "workflow"
FLOW_OPTIONS: dict[str, type] = {
    "snapshots": dict,
    "distribute_slack": bool,
    "x_tol": float,
}
"""The arguments of the power flow that a stage can have."""


class WorkflowInfo(BatchInfo):
    """The last run of the workflow, see run_workflow and get_workflow."""

    runs: list[BatchRun]


class Recipe(TypedDict):
    """The workflow of the network. `workflow` in get_state has its last run."""

    stages: list[Json]
    """Without what is left at its default. Empty if there is no workflow."""
    yaml: str
    """The same for the Python package pypsa_workflows."""
    starts_from: list[str | None]
    """The stage that each one builds on. Null for the network."""
    problem: str | None
    """Why it does not fit the network any more."""
    can_undo: bool


def describe(n: pypsa.Network, notes: Json, can_undo: bool) -> Recipe:
    stages = read(notes)
    text, problem = "", None
    parents: list[str | None] = []
    if stages:
        found = recipe(stages)
        text = found.to_yaml()
        at = [found.parent(i) for i in range(len(stages))]
        parents = [None if i is None else found.stages[i].name for i in at]
        try:
            check(n, stages)
        except ActionError as error:
            problem = str(error)
    return {
        "stages": stages,
        "yaml": text,
        "starts_from": parents,
        "problem": problem,
        "can_undo": can_undo,
    }


def read(notes: Json) -> list[Json]:
    """The stages. A file can come from anywhere."""
    kept = notes.get(NOTE)
    stages = kept.get("stages") if isinstance(kept, dict) else None
    try:
        return recipe(stages).to_dict()["stages"] if stages else []
    except ActionError:
        return []


def recipe(stages: list[Json]) -> Workflow:
    try:
        return Workflow.from_dict({"stages": stages})
    except ValueError as error:
        raise ActionError(str(error)) from None


def check(n: pypsa.Network, stages: list[Json]) -> Workflow:
    """Say what is wrong before anything runs."""
    found = recipe(stages)
    try:
        found.check(n)
    except ValueError as error:
        raise ActionError(str(error)) from None
    for stage in found.stages:
        try:
            check_options(n, stage)
        except ActionError as error:
            raise ActionError(f"Stage '{stage.name}': {error}") from None
    return found


def check_options(n: pypsa.Network, stage: Stage) -> None:
    options = dict(stage.options)
    is_flow = stage.run == "power_flow"
    known = list(FLOW_OPTIONS) if is_flow else list(settings.DEFAULTS)
    if unknown := sorted(set(options) - set(known)):
        raise ActionError(
            f"It has no option {', '.join(unknown)}, only {', '.join(known)}."
        )
    if is_flow and n.has_scenarios:
        raise ActionError("PyPSA has no power flow with scenarios.")
    if is_flow and stage.overrides:
        raise ActionError("A power flow has no custom constraints.")
    for name, value in options.items():
        if is_flow and name != "snapshots":
            kind = FLOW_OPTIONS[name]
            if not isinstance(value, (float, int) if kind is float else kind):
                raise ActionError(f"'{name}' cannot be '{value}'.")
        elif not settings.is_valid(name, value):
            raise ActionError(f"'{name}' cannot be '{value}'.")
    if window := options.get("snapshots"):
        settings.fit(n, window)


def settings_of(n: pypsa.Network, options: Json) -> Settings:
    """Those of the network, with what a stage has of its own."""
    return {**settings.read(n), **options}  # type: ignore[typeddict-item]


def is_plain(stage: Stage) -> bool:
    """Whether it optimizes the network as it is, like the button does."""
    changes = (stage.inputs, stage.scale, stage.overrides, stage.options)
    return stage.run == "optimize" and not any(changes)


def plan(stages: list[Json], options: Json) -> list[StepPlan]:
    return [
        StepPlan("workflow", stage["name"], {"stage": stage, **options}, apart=True)
        for stage in stages
    ]


@dataclass(kw_only=True)
class WorkflowRuns(Batch):
    kind = "workflow"
    action = "run_workflow"

    stages: list[Json]
    options: Json
    """How to solve it."""

    @property
    def label(self) -> str:
        return "Workflow"

    def rename(self, type_: str, old: str, new: str) -> None:
        self.stages = rename_in(self.stages, (type_, old, new))

    def start(self, n: pypsa.Network, steps: list[StepPlan]) -> list[StepPlan]:
        check(n, self.stages)
        return plan(self.stages, self.options)

    def is_changed(self, notes: Json) -> bool:
        return read(notes) != self.stages

    @property
    def what(self) -> Any:
        return self.stages

    @what.setter
    def what(self, what: Any) -> None:
        self.stages = what

    def info(self, state: BatchInfo) -> WorkflowInfo:
        return {**state, "runs": [run.info() for run in self.runs]}
