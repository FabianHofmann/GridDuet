"""Start, follow and cancel an optimization."""

from typing import Annotated, TypedDict

import linopy
from pydantic import Field

from pypsa_gui.core.grid import ActionError, Json
from pypsa_gui.core.registry import action
from pypsa_gui.core.runs import Run, StepPlan
from pypsa_gui.core.session import Session, ViewRequest
from pypsa_gui.features.optimization.options import Option, check


class SolverLog(TypedDict):
    lines: list[str]
    total: int


@action()
def list_solvers(s: Session) -> list[str]:
    """List the solvers that are installed. HiGHS is always there."""
    return list(linopy.available_solvers)


Solver = Annotated[str, Field(description="See list_solvers")]
Options = Annotated[
    dict[str, Option] | None,
    Field(
        description="Options with the solver's own names. For HiGHS for example "
        "`time_limit` in seconds, `mip_rel_gap`, `threads`, and `solver`: "
        "'simplex', 'ipm' or 'pdlp'. Others may be refused."
    ),
]
Linearized = Annotated[
    bool, Field(description="Let units be partly on. Faster, and the run has prices")
]


def settings(solver: str, options: dict[str, Option] | None, linearized: bool) -> Json:
    if solver not in linopy.available_solvers:
        raise ActionError(f"The solver '{solver}' is not installed. See list_solvers.")
    return {
        "solver": solver,
        "options": check(solver, options or {}),
        "linearized_unit_commitment": linearized,
    }


@action(summary=lambda s, **_: "Start the optimization", works_on_draft=False)
def optimize(
    s: Session,
    solver: Solver = "highs",
    options: Options = None,
    linearized_unit_commitment: Linearized = False,
) -> Run:
    """Start the cost optimization and return at once.

    Call get_state with `wait` until `optimization.status` is no longer 'running', then
    get_statistics. See get_solver_log if it takes long or fails.
    """
    chosen = settings(solver, options, linearized_unit_commitment)
    return s.start_run([StepPlan("optimize", "Optimization", chosen)])


@action(summary=lambda s, solver="highs", **_: f"Change the solver settings: {solver}")
def set_solver_settings(
    s: Session,
    solver: Solver = "highs",
    options: Options = None,
    linearized_unit_commitment: Linearized = False,
) -> ViewRequest:
    """Set what the button Optimize of the human uses. This replaces all settings.

    Your own runs use only what you give to optimize.
    """
    chosen = settings(solver, options, linearized_unit_commitment)
    return s.show("set_solver_settings", **chosen)


@action(summary=lambda s: "Cancel the optimization")
def cancel_optimization(s: Session) -> Json:
    """Stop the running optimization. The results of the run before it stay."""
    s.cancel_run()
    return {"status": "cancelled"}


@action()
def get_solver_log(s: Session, limit: Annotated[int, Field(ge=1)] = 60) -> SolverLog:
    """Read the last lines that the solver printed, also while it runs."""
    lines = s.solver_log().splitlines()
    return {"lines": lines[-limit:], "total": len(lines)}
