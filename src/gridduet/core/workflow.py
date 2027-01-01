"""The workflow of a network: a chain of optimizations and power flows.

Its recipe is a note beside the network. The package `pypsa_workflows` reads and runs
it.
"""

import json
import math
from dataclasses import dataclass
from typing import Any, Literal, Self, TypedDict

import pypsa
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from gridduet.core import settings
from gridduet.core.batch import Batch, BatchInfo, BatchRun
from gridduet.core.catalogue import ComponentType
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


Value = float | bool | str | list[float]
Patch = dict[ComponentType, dict[str, Value | dict[str, Value]]]


class StageInput(BaseModel):
    """One optimization or power flow of the workflow."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60, description="Unique, such as plan")
    run: Literal["optimize", "power_flow"] = "optimize"
    after: str | None = Field(
        None,
        description="The earlier stage that it starts from. By default the one before "
        "it. The first one starts from the network",
    )
    handover: dict[str, Literal["set", "min", "max"] | list[ComponentType]] = Field(
        default_factory=dict,
        description="What it takes from the solution of that stage: `p_nom`, `s_nom` "
        "and `e_nom` are capacities, with 'set' to keep them, 'min' for at least and "
        "'max' for at most. {p: 'set'} keeps the dispatch, which a power flow needs. "
        "`components` limits all that to some types",
    )
    scale: Patch = Field(
        default_factory=dict,
        description="Factors for inputs, by type and attribute: "
        "{Load: {p_set: 1.1}}, or for some: {Generator: {marginal_cost: {gas: 2}}}",
    )
    inputs: Patch = Field(
        default_factory=dict,
        description="New values in the same form. A list is one for each snapshot. "
        "{Generator: {control: 'PV'}} lets generators hold the voltage in a power flow",
    )
    overrides: list[Json] = Field(
        default_factory=list,
        description="Custom constraints for this stage only, in the form of "
        "set_override. Those of the network count for all",
    )
    options: Json = Field(
        default_factory=dict,
        description="Settings that differ from those of the network, with the names of "
        "set_optimization_settings, such as {snapshots: {first: '2030-01-01', last: "
        "'2030-01-14'}}. If a network is too large, give the stage that expands "
        "`grouped_hours`, and the next one `rolling_horizon`. For a power flow: "
        "`snapshots`, by default those that the stage before has solved, "
        "`distribute_slack` and `x_tol`",
    )

    @model_validator(mode="after")
    def is_finite(self) -> Self:
        """JSON, and so the page, has no other numbers."""
        if not finite([self.scale, self.inputs, self.overrides, self.options]):
            raise ValueError("infinite numbers and NaN are not possible here")
        return self


def finite(value: Any) -> bool:
    if isinstance(value, dict):
        return all(map(finite, value.values()))
    if isinstance(value, list):
        return all(map(finite, value))
    return not isinstance(value, float) or math.isfinite(value)


def as_input(stage: Any) -> StageInput:
    """Check plain data from a file or a text."""
    try:
        return StageInput.model_validate(stage)
    except ValidationError as error:
        first = error.errors()[0]
        where = "".join(f"{part}: " for part in first["loc"])
        name = stage.get("name") if isinstance(stage, dict) else None
        raise ActionError(f"Stage '{name}': {where}{first['msg']}") from None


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
    text = ""
    parents: list[str | None] = []
    if stages:
        found = recipe(stages)
        text = found.to_yaml()
        at = [found.parent(i) for i in range(len(stages))]
        parents = [None if i is None else found.stages[i].name for i in at]
    return {
        "stages": stages,
        "yaml": text,
        "starts_from": parents,
        "problem": problem_of(n, stages),
        "can_undo": can_undo,
    }


def without_yaml(_: Any, answer: Json) -> Json:
    """For the agent, who has the same as `stages`."""
    return {key: value for key, value in answer.items() if key != "yaml"}


def problem_of(n: pypsa.Network, stages: list[Json]) -> str | None:
    """Why the stages do not fit the network."""
    try:
        if stages:
            check(n, stages)
    except ActionError as error:
        return str(error)
    return None


def read(notes: Json) -> list[Json]:
    """The stages. A file can come from anywhere."""
    kept = notes.get(NOTE)
    stages = kept.get("stages") if isinstance(kept, dict) else None
    if not isinstance(stages, list) or not stages:
        return []
    try:
        for stage in stages:
            as_input(stage)
        return recipe(stages).to_dict()["stages"]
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
    if is_flow and (n.has_scenarios or n.has_periods):
        what = "scenarios" if n.has_scenarios else "investment periods"
        raise ActionError(f"PyPSA has no power flow with {what}.")
    if is_flow and stage.overrides:
        raise ActionError("A power flow has no custom constraints.")
    for name, value in options.items():
        if is_flow and name != "snapshots":
            kind = FLOW_OPTIONS[name]
            is_number = type(value) in (float, int) and value > 0
            if not (is_number if kind is float else isinstance(value, kind)):
                raise ActionError(f"'{name}' cannot be '{value}'.")
        elif not settings.is_valid(name, value):
            raise ActionError(f"'{name}' cannot be '{value}'.")
    if groups := options.get("grouped_hours"):
        settings.check_grouping(groups)
    if windows := options.get("rolling_horizon"):
        settings.check_horizon(n, windows)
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

    @property
    def key(self) -> str:
        return f"{self.title} {json.dumps(self.stages, sort_keys=True)}"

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
