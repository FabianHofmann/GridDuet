"""Set up, start, follow and cancel an optimization."""

from typing import Annotated, Any, Literal, TypedDict

import linopy
from pydantic import Field

from gridduet.core import settings
from gridduet.core.grid import ActionError, Json
from gridduet.core.registry import action
from gridduet.core.runs import Run, StepPlan
from gridduet.core.session import Session, ViewRequest
from gridduet.core.settings import CycleBasis, Losses, Settings, Window
from gridduet.features.optimization.options import Option, check


class SolverLog(TypedDict):
    lines: list[str]
    total: int


class TimeRange(TypedDict):
    """The snapshots that can be chosen. Each investment period has them."""

    count: int
    first: str
    last: str
    are_times: bool
    """False if they are only names."""


class OptimizationSettings(TypedDict):
    settings: Settings
    changed: list[str]
    """Those that are not the defaults of PyPSA."""
    snapshots: TimeRange
    optimized: int
    """How many snapshots the optimization has, in all investment periods."""
    problem: str | None
    """Why the chosen snapshots do not fit the network any more."""
    solvers: list[str]
    """Those that are installed. HiGHS is always there."""


Solver = Annotated[str, Field(description="See get_optimization_settings")]
Options = Annotated[
    dict[str, Option] | None,
    Field(
        description="Options with the solver's own names. For HiGHS for example "
        "`time_limit` in seconds, `mip_rel_gap`, `threads`, and `solver`: "
        "'simplex', 'ipm' or 'pdlp'. Others may be refused."
    ),
]


def chosen(solver: str, options: dict[str, Option] | None) -> Json:
    if solver not in linopy.available_solvers:
        raise ActionError(
            f"The solver '{solver}' is not installed. See get_optimization_settings."
        )
    return {"solver": solver, "options": check(solver, options or {})}


@action()
def get_optimization_settings(s: Session) -> OptimizationSettings:
    """Get the arguments that PyPSA optimizes the network with, and the solvers.

    The solver that the human has chosen is `solver_settings` in `view` of get_state.
    """
    n = s.network
    index = settings.times(n)
    problem, count = None, len(n.snapshots)
    try:
        window = settings.window(n)
        count = count if window is None else int(window.sum())
    except ActionError as error:
        problem = str(error)
    return {
        "settings": settings.read(n),
        "changed": list(settings.changed(n)),
        "snapshots": {
            "count": len(index),
            "first": settings.label(index[0]),
            "last": settings.label(index[-1]),
            "are_times": index.dtype.kind == "M",
        },
        "optimized": count,
        "problem": problem,
        "solvers": list(linopy.available_solvers),
    }


def check_losses(losses: Losses) -> Losses:
    """Only what belongs to the mode, or an error that says what is wrong."""
    of_mode = {
        "off": set(),
        "secants": {"max_segments", "atol", "rtol"},
        "tangents": {"segments"},
    }[losses["mode"]]
    if others := sorted(set(losses) - of_mode - {"mode"}):
        raise ActionError(f"{', '.join(others)} do not belong to {losses['mode']}.")
    for name in ("segments", "max_segments"):
        if losses.get(name, 1) < 1:  # type: ignore[operator]
            raise ActionError(f"'{name}' must be at least 1.")
    for name in ("atol", "rtol"):
        if not 0 < losses.get(name, 1) < float("inf"):  # type: ignore[operator]
            raise ActionError(f"'{name}' must be more than 0.")
    if losses["mode"] == "tangents" and "segments" not in losses:
        return {"mode": "tangents", "segments": 3}
    return losses


def summary(s: Session, reset: bool = False, **given: Any) -> str:
    texts = ["Reset the optimization settings"] if reset else []
    texts += [
        f"{settings.NAMES[name]}: {settings.in_words(name, value)}"
        for name, value in given.items()
        if value is not None
    ]
    return "; ".join(texts) or "Change no optimization setting"


Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]


@action(summary=summary, edits_network=True)
def set_optimization_settings(
    s: Session,
    snapshots: Annotated[
        Window | None,
        Field(
            description="Optimize only from `first` to `last`, such as '2030-01-31' or "
            "'2030-01-31T12:00'. {} is all. With periods, it counts in each"
        ),
    ] = None,
    transmission_losses: Annotated[
        Losses | None,
        Field(
            description="Losses of lines and transformers with an `r`. 'secants' "
            "can have `atol` in MW (1), `rtol` (0.1) and `max_segments` (20), "
            "'tangents' has `segments`"
        ),
    ] = None,
    linearized_unit_commitment: Annotated[
        bool | None,
        Field(description="Let units be partly on. Faster, and the run has prices"),
    ] = None,
    committable_big_m: Annotated[
        Positive | Literal["automatic"] | None,
        Field(description="For units that are on or off and can also expand"),
    ] = None,
    include_objective_constant: Annotated[
        bool | None,
        Field(
            description="Count the capital cost of existing capacity that can expand"
        ),
    ] = None,
    objective_scaling: Annotated[
        Positive | None,
        Field(description="Factor for the solver only. Results keep their units"),
    ] = None,
    cycle_basis_method: CycleBasis | None = None,
    assign_all_duals: Annotated[
        bool | None,
        Field(description="Keep the shadow prices of all limits in the network file"),
    ] = None,
    consistency_check: Annotated[
        bool | None, Field(description="Check the inputs before each run")
    ] = None,
    reset: Annotated[
        bool, Field(description="Start from the defaults of PyPSA")
    ] = False,
) -> OptimizationSettings:
    """Set the arguments that PyPSA optimizes the network with.

    What you leave out stays. They are saved with the network and count for all runs,
    those of the human and yours. The solver is not among them: see optimize, and
    set_solver_settings for the human.
    """
    n = s.network
    given: Json = {
        "snapshots": None if snapshots is None else settings.fit(n, snapshots),
        "transmission_losses": transmission_losses
        and check_losses(transmission_losses),
        "linearized_unit_commitment": linearized_unit_commitment,
        "committable_big_m": committable_big_m,
        "include_objective_constant": include_objective_constant,
        "objective_scaling": objective_scaling,
        "cycle_basis_method": cycle_basis_method,
        "assign_all_duals": assign_all_duals,
        "consistency_check": consistency_check,
    }
    before = settings.DEFAULTS if reset else settings.read(n)
    after = {**before, **{k: v for k, v in given.items() if v is not None}}
    settings.write(n, after)  # type: ignore[arg-type]
    return get_optimization_settings(s)


@action(summary=lambda s, **_: "Start the optimization", works_on_draft=False)
def optimize(
    s: Session,
    solver: Solver = "highs",
    options: Options = None,
) -> Run:
    """Start the cost optimization and return at once.

    It uses the settings of the network, see get_optimization_settings.
    Call get_state with `wait` until `optimization.status` is no longer 'running', then
    get_statistics. See get_solver_log if it takes long or fails.
    """
    settings.window(s.network)
    return s.start_run([StepPlan("optimize", "Optimization", chosen(solver, options))])


@action(summary=lambda s, solver="highs", **_: f"Change the solver settings: {solver}")
def set_solver_settings(
    s: Session,
    solver: Solver = "highs",
    options: Options = None,
) -> ViewRequest:
    """Set the solver that the button Optimize of the human uses. This replaces all.

    Your own runs use only what you give to optimize.
    """
    return s.show("set_solver_settings", **chosen(solver, options))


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
