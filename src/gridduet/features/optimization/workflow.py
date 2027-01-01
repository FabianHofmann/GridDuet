"""Set up and run a chain of optimizations and power flows."""

import traceback
from collections.abc import Callable, Iterator, Mapping
from typing import Annotated, Any

import pandas as pd
import pypsa
from pydantic import Field

from gridduet.core import grouping, parts, settings
from gridduet.core import workflow as flows
from gridduet.core.grid import ActionError, Json
from gridduet.core.registry import action
from gridduet.core.runs import OUTCOMES, Run, StepDone, StepFailed, tell_run, whole_plan
from gridduet.core.session import Session
from gridduet.core.workflow import Recipe, StageInput
from gridduet.features.optimization.actions import (
    Options,
    Solver,
    Wait,
    chosen,
    until_done,
)
from gridduet.features.optimization.steps import optimize
from pypsa_workflows import (
    Runner,
    Stage,
    StageFailed,
    Workflow,
    power_flow,
)


def from_yaml(text: str) -> list[StageInput]:
    try:
        stages = Workflow.from_yaml(text).to_dict()["stages"]
    except ValueError as error:
        raise ActionError(str(error)) from None
    return [flows.as_input(plain(stage)) for stage in stages]


def plain(value: Any) -> Any:
    """Without the dates that YAML reads."""
    if isinstance(value, Mapping):
        return {str(key): plain(one) for key, one in value.items()}
    if isinstance(value, list | tuple):
        return [plain(one) for one in value]
    is_known = value is None or isinstance(value, str | int | float | bool)
    return value if is_known else str(value)


def name_workflow(
    s: Session,
    stages: list[Any] | None = None,
    yaml: str | None = None,
    undo: bool = False,
) -> str:
    if undo:
        return "Undo the last change of the workflow"
    if yaml is not None:
        return "Write the workflow as YAML"
    if not stages:
        return "Remove the workflow"
    names = [x["name"] if isinstance(x, dict) else x.name for x in stages]
    return f"Set the workflow: {', '.join(names)}"


@action(summary=name_workflow, works_on_draft=False, tell=flows.without_yaml)
def set_workflow(
    s: Session,
    stages: Annotated[
        list[StageInput] | None,
        Field(
            description="All of them, in the order in which they run. None or an empty "
            "list removes the workflow"
        ),
    ] = None,
    yaml: Annotated[
        str | None, Field(description="The same as YAML, instead of `stages`")
    ] = None,
    undo: Annotated[
        bool,
        Field(
            description="Take back the last change of the workflow, of the human or of "
            "you, instead of `stages`"
        ),
    ] = False,
) -> Recipe:
    """Set the stages of the workflow, in the place of the present ones.

    Each stage starts with the inputs of the one before it, as that one has changed
    them, and takes what `handover` says from its solution. So a usual one is: first
    expand the capacities, then keep them and optimize the dispatch with another demand,
    and then a power flow with that dispatch. The network itself stays as it is, so this
    is never part of a proposal: it happens at once, but not while one waits. A file
    keeps the workflow. The action `undo` does not take it back. To run it, call
    run_workflow.
    """
    if undo:
        if stages or yaml is not None:
            raise ActionError("Give only one of `stages`, `yaml` and `undo`.")
        s.undo_note(flows.NOTE)
        return flows.describe(s.network, s.notes, bool(s.note_steps.get(flows.NOTE)))
    if yaml is not None:
        if stages:
            raise ActionError("Give either `stages` or `yaml`.")
        stages = from_yaml(yaml) if yaml.strip() else []
    given = [stage.model_dump(exclude_defaults=True) for stage in stages or []]
    if given:
        given = flows.recipe(given).to_dict()["stages"]
        # One that does not fit any more can be mended step by step.
        if flows.problem_of(s.network, flows.read(s.notes)) is None:
            flows.check(s.network, given)
    if given != flows.read(s.notes):
        s.note(flows.NOTE, {"stages": given})
    return flows.describe(s.network, s.notes, bool(s.note_steps.get(flows.NOTE)))


@action(
    summary=lambda s, **_: f"Run {len(flows.read(s.notes))} stages of the workflow",
    works_on_draft=False,
    tell=tell_run,
)
def run_workflow(
    s: Session, solver: Solver = "highs", options: Options = None, wait: Wait = 0
) -> Run:
    """Run all stages of the workflow, one after the other.

    Wait as with optimize, then read get_workflow. Each stage is a run, so
    show_cases chooses which `runs` the views show and compare. They replace those of
    the last sensitivity or workflow. If a stage has no solution, those that build on
    it do not run. Only a first stage without any changes gives the network itself new
    results. duplicate_network with `run` opens a stage as a network.
    """
    if not flows.read(s.notes):
        raise ActionError("There is no workflow yet. See set_workflow.")
    if s.network.buses.empty:
        raise ActionError("The network has no buses yet, so there is nothing to run.")
    settings.require_valid(s.network)
    run = s.start_workflow(chosen(solver, options))
    return until_done(s, run, wait)


Done = tuple[str, pd.Index]


def runners(start: pypsa.Network, how: Json) -> dict[str, Runner]:
    """How a stage runs here: with the settings, messages and checks of a single run."""

    def optimize_stage(n: pypsa.Network, stage: Stage, snapshots: pd.Index) -> Done:
        # Those of the stage before do not count here.
        settings.write(n, flows.settings_of(start, dict(stage.options)))
        overrides = list(stage.overrides)
        message = optimize(n, how["solver"], how["options"], overrides=overrides)
        # The model can be one of a window or of groups, so it does not know them all.
        chosen = settings.window(n)
        return message, n.snapshots if chosen is None else n.snapshots[chosen]

    def flow_stage(n: pypsa.Network, stage: Stage, snapshots: pd.Index) -> Done:
        n.meta = {key: value for key, value in n.meta.items() if key != OUTCOMES}
        # It has its own results for each snapshot.
        grouping.forget(n)
        if window := stage.options.get("snapshots"):
            settings.write(n, {**settings.read(n), "snapshots": window})
        message, solved = power_flow(n, stage, snapshots)
        return f"{message}.", solved

    def safely(run: Runner) -> Runner:
        def guarded(n: pypsa.Network, stage: Stage, snapshots: pd.Index) -> Done:
            try:
                return run(n, stage, snapshots)
            except StageFailed:
                raise
            except StepFailed as error:
                raise StageFailed(str(error)) from None
            except Exception as error:
                # Other branches may still have a solution.
                traceback.print_exc()
                raise StageFailed(f"{type(error).__name__}: {error}") from None

        return guarded

    return {"optimize": safely(optimize_stage), "power_flow": safely(flow_stage)}


@whole_plan("workflow")
def run_stages(
    n: pypsa.Network, steps: list[Json], begin: Callable[[int], None]
) -> Iterator[StepDone]:
    workflow = flows.recipe([step["stage"] for step in steps])
    results = workflow.iterate(
        n, runners(n, steps[0]), lambda i, _: begin(i), parts.copy_network
    )
    for result in results:
        if result.network is not None:
            yield StepDone("solved", result.message, result.network)
        else:
            is_failed = result.status == "failed"
            yield StepDone("failed" if is_failed else "cancelled", result.message)
