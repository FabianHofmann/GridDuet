"""Set up, start, follow and cancel an optimization."""

import time
from contextlib import suppress
from typing import Annotated, Any, Literal, NotRequired, TypedDict, cast

import linopy
import pypsa
from pydantic import Field

from gridduet.core import checks, parts, settings, sweep
from gridduet.core.catalogue import ComponentType
from gridduet.core.grid import ActionError, Change, Json
from gridduet.core.registry import action, later
from gridduet.core.runs import Run, StepFailed, StepPlan, tell_run
from gridduet.core.session import Session, ViewRequest
from gridduet.core.settings import (
    CycleBasis,
    GroupedHours,
    Horizon,
    Losses,
    Settings,
    Window,
)
from gridduet.core.where import Many, Wanted, Where, label, named
from gridduet.features.optimization.options import Option, check
from gridduet.features.optimization.outcomes import Outcome, read_outcomes
from gridduet.features.optimization.profiles import Profiles, read_profiles
from gridduet.features.optimization.rolling import (
    count_windows,
    not_fixed,
    require_fixed,
)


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
    solved: int
    """The same after they are grouped."""
    windows: int
    """In how many parts a rolling horizon solves them. 1 is all at once."""
    expandable: int
    """How many components can expand, which a rolling horizon cannot decide."""
    problem: str | None
    """Why the chosen snapshots do not fit the network any more."""
    solvers: list[str]
    """Those that are installed. HiGHS is always there."""
    profiles: NotRequired[Profiles | None]
    """Only if asked for. None if the chosen snapshots do not fit."""


class NetworkCheck(TypedDict):
    findings: list[checks.Oddity]
    """What is allowed, but hardly meant like this. Optimizing does not tell."""
    limits: list[checks.Coverage]
    """What each limit of the whole network counts now."""
    outcomes: list[Outcome]
    """How much of the limits and custom constraints the last run has used."""
    outdated: bool
    """The network has changed since that run."""


LONGEST_WAIT = 50
"""Seconds. Agents give up a call that takes longer than a minute."""
Solver = Annotated[str, Field(description="See get_optimization_settings")]
Wait = Annotated[
    int,
    Field(
        ge=0,
        description="Seconds to wait for the end, at most 50. By default it returns "
        "at once",
    ),
]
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


def without_points(s: Session, answer: Any) -> Json:
    """What the charts draw is long, and the lowest and highest values say it."""
    if not answer.get("profiles"):
        return answer
    told = {
        "mean_hours": answer["profiles"]["mean_hours"],
        "in_percent": {
            profile["name"]: {
                "before": profile["ends_before"],
                "after": profile["ends_after"],
            }
            for profile in answer["profiles"]["profiles"]
        },
    }
    return {**answer, "profiles": told}


@action(tell=without_points)
def get_optimization_settings(
    s: Session,
    profiles: Annotated[
        bool,
        Field(
            description="Also the lowest and highest demand, wind and sun before and "
            "after the hours are grouped, in %, to see what that loses"
        ),
    ] = False,
) -> OptimizationSettings:
    """Get the arguments that PyPSA optimizes the network with, and the solvers.

    The solver that the human has chosen is `solver_settings` in `view` of get_state.
    """
    n = s.network
    index = settings.times(n)
    problem, count, solved, windows = None, len(n.snapshots), len(n.snapshots), 1
    try:
        window = settings.window(n)
        count = solved = count if window is None else int(window.sum())
        solved = settings.count_groups(n)
        if (rolling := settings.windows(n)) is not None:
            windows = count_windows(solved, *rolling)
    except ActionError as error:
        problem = str(error)
    found: OptimizationSettings = {
        "settings": settings.read(n),
        "changed": list(settings.changed(n)),
        "snapshots": {
            "count": len(index),
            "first": settings.label(index[0]),
            "last": settings.label(index[-1]),
            "are_times": index.dtype.kind == "M",
        },
        "optimized": count,
        "solved": solved,
        "windows": windows,
        "expandable": len(not_fixed(n)),
        "problem": problem,
        "solvers": list(linopy.available_solvers),
    }
    if not profiles:
        return found
    if problem is not None:
        found["profiles"] = None
        return found
    copy = parts.copy_network(n)

    def look() -> OptimizationSettings:
        found["profiles"] = read_profiles(copy)
        return found

    return later(look)


def merge_losses(before: Losses, given: Losses) -> Losses:
    """Change some options of the mode, or start with another one."""
    mode = given["mode"]
    of_mode = {
        "off": set(),
        "secants": {"max_segments", "atol", "rtol"},
        "tangents": {"segments"},
    }[mode]
    if others := sorted(set(given) - of_mode - {"mode"}):
        raise ActionError(f"{', '.join(others)} do not belong to {mode}.")
    merged: Json = {**before, **given} if before["mode"] == mode else {**given}
    found = {name: value for name, value in merged.items() if value is not None}
    for name in ("segments", "max_segments"):
        if found.get(name, 1) < 1:
            raise ActionError(f"'{name}' must be at least 1.")
    for name in ("atol", "rtol"):
        if not 0 < found.get(name, 1) < float("inf"):
            raise ActionError(f"'{name}' must be more than 0.")
    if mode == "tangents":
        found.setdefault("segments", 3)
    return cast(Losses, found)


def merge_grouping(before: GroupedHours, given: GroupedHours) -> GroupedHours:
    """Another number for the same mode, or another mode with its usual number."""
    settings.check_grouping(given)
    mode = given["mode"]
    if mode == "off":
        return {"mode": mode}
    usual = {"hours": settings.DEFAULT_HOURS, "segments": settings.DEFAULT_SEGMENTS}
    known = before.get(mode) if mode not in given else given.get(mode)
    return cast(GroupedHours, {"mode": mode, mode: known or usual[mode]})


def merge_horizon(n: pypsa.Network, before: Horizon, given: Horizon) -> Horizon:
    merged = cast(Horizon, {**before, **given})
    if merged.get("horizon") is None and not given.get("overlap"):
        # Without windows, nothing can overlap.
        return {}
    settings.check_horizon(n, merged)
    return cast(Horizon, {name: value for name, value in merged.items() if value})


def merge(
    s: Session,
    before: Settings,
    snapshots: Window | None = None,
    grouped_hours: GroupedHours | None = None,
    rolling_horizon: Horizon | None = None,
    transmission_losses: Losses | None = None,
    **_: Any,
) -> Json:
    """The arguments that have several parts, with the parts that are left out."""
    found: Json = {}
    if snapshots is not None:
        window = cast(Window, {**before["snapshots"], **snapshots})
        found["snapshots"] = settings.fit(s.network, window)
    if grouped_hours is not None:
        found["grouped_hours"] = merge_grouping(before["grouped_hours"], grouped_hours)
    if rolling_horizon is not None:
        found["rolling_horizon"] = merge_horizon(
            s.network, before["rolling_horizon"], rolling_horizon
        )
    if transmission_losses is not None:
        old = before["transmission_losses"]
        found["transmission_losses"] = merge_losses(old, transmission_losses)
    return found


def summary(
    s: Session, reset: bool | Literal["time", "others"] = False, **given: Any
) -> str:
    """Says what holds from then on, also for what was changed only in part."""
    before = without(settings.read(s.network), reset)
    # What does not fit is described as it was given. The action says what is wrong.
    with suppress(ActionError):
        given = {**given, **merge(s, before, **given)}
    what = "time axis" if reset == "time" else "optimization settings"
    texts = [f"Reset the {what}"] if reset else []
    texts += [
        f"{settings.NAMES[name]}: {settings.in_words(name, value)}"
        for name, value in given.items()
        if value is not None
    ]
    return "; ".join(texts) or "Change no optimization setting"


Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]


def without(before: Settings, reset: bool | Literal["time", "others"]) -> Settings:
    """With the defaults of what is reset."""
    found = {
        name: settings.DEFAULTS[name]  # type: ignore[literal-required]
        if reset is True or reset == ("time" if name in settings.TIME else "others")
        else value
        for name, value in before.items()
    }
    return cast(Settings, found)


@action(summary=summary, edits_network=True)
def set_optimization_settings(
    s: Session,
    snapshots: Annotated[
        Window | None,
        Field(
            description="Optimize only from `first` to `last`, such as '2030-01-31' or "
            "'2030-01-31T12:00'. An end that you leave out stays, and null is that of "
            "all. With periods, it counts in each"
        ),
    ] = None,
    grouped_hours: Annotated[
        GroupedHours | None,
        Field(
            description="Take neighbouring snapshots together, so that a large network "
            "needs less memory and time. 'hours' are blocks of `hours` (3), and "
            "'segments' are `segments` (1500) of any length, short where demand and "
            "weather change fast. The results then have one value for each group"
        ),
    ] = None,
    rolling_horizon: Annotated[
        Horizon | None,
        Field(
            description="Optimize the dispatch in windows of `horizon` snapshots, each "
            "from where the one before has ended, such as 168 hours. The next one "
            "solves the last `overlap` of them again. It cannot choose capacities, so "
            "first fix them in a stage of set_workflow. A coarse plan of the whole "
            "time guides storage and the limits. `horizon` null is all at once"
        ),
    ] = None,
    transmission_losses: Annotated[
        Losses | None,
        Field(
            description="Losses of lines and transformers with an `r`. 'secants' "
            "can have `atol` in MW (1), `rtol` (0.1) and `max_segments` (20), "
            "'tangents' has `segments`. What you leave out stays if the mode does"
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
        bool | Literal["time", "others"],
        Field(
            description="Start from the defaults of PyPSA: for all, only for the "
            "`time` (snapshots and grouped hours), or for all `others`"
        ),
    ] = False,
) -> OptimizationSettings:
    """Set the arguments that PyPSA optimizes the network with.

    What you leave out stays. They are saved with the network and count for all runs,
    those of the human and yours. The solver is not among them: see optimize, and
    set_solver_settings for the human.
    """
    n = s.network
    before = without(settings.read(n), reset)
    given: Json = {
        **merge(
            s,
            before,
            snapshots=snapshots,
            grouped_hours=grouped_hours,
            rolling_horizon=rolling_horizon,
            transmission_losses=transmission_losses,
        ),
        "linearized_unit_commitment": linearized_unit_commitment,
        "committable_big_m": committable_big_m,
        "include_objective_constant": include_objective_constant,
        "objective_scaling": objective_scaling,
        "cycle_basis_method": cycle_basis_method,
        "assign_all_duals": assign_all_duals,
        "consistency_check": consistency_check,
    }
    after = {**before, **{k: v for k, v in given.items() if v is not None}}
    settings.write(n, after)  # type: ignore[arg-type]
    return get_optimization_settings(s)


@action()
def check_network(s: Session) -> NetworkCheck:
    """Find what makes the results wrong or impossible, without an error from PyPSA.

    For example a limit that covers nothing, a wind farm without a profile, or a bus
    that needs more than can reach it. After a run, it also says how much of each
    limit was used. Check the network before you optimize it, and when a run fails.
    """
    n = parts.copy_network(s.network)
    outcomes, outdated = read_outcomes(s.solved), s.results_outdated

    def look() -> NetworkCheck:
        return {
            "findings": checks.check(n),
            "limits": checks.coverage(checks.first_scenario(n)),
            "outcomes": outcomes,
            "outdated": outdated,
        }

    return later(look)


def require_runnable(n: pypsa.Network) -> None:
    """Say at once what the run would refuse."""
    settings.require_valid(n)
    windows = settings.windows(n)
    if windows is None or count_windows(settings.count_groups(n), *windows) == 1:
        return
    try:
        require_fixed(n)
    except StepFailed as error:
        raise ActionError(str(error)) from None


def until_done(s: Session, run: Run, wait: int) -> Run:
    """Answer once the run has ended, so that the agent need not ask again."""

    def follow() -> Run:
        end = time.monotonic() + min(wait, LONGEST_WAIT)
        while run.status in {"queued", "running"} and time.monotonic() < end:
            if not any(document.run is run for document in s.documents):
                raise ActionError("Its network was closed, so this run has stopped.")
            time.sleep(0.05)
        with s.lock:
            return run

    return later(follow, now=run, is_done=True) if wait else run


@action(
    summary=lambda s, **_: "Start the optimization",
    works_on_draft=False,
    tell=tell_run,
)
def optimize(
    s: Session,
    solver: Solver = "highs",
    options: Options = None,
    wait: Wait = 0,
) -> Run:
    """Start the cost optimization.

    It uses the settings of the network, see get_optimization_settings. If another
    network is being optimized, it is `queued` and starts after that one. Once it is
    `solved`, read get_statistics. If it is still `queued` or `running` after `wait`,
    call get_state with `wait`. The human can cancel it. See get_solver_log if it takes
    long or fails.
    """
    if s.network.buses.empty:
        raise ActionError(
            "The network has no buses yet, so there is nothing to optimize. Add a bus "
            "with a load and a generator first."
        )
    require_runnable(s.network)
    run = s.start_run([StepPlan("optimize", "Optimization", chosen(solver, options))])
    return until_done(s, run, wait)


def name_sensitivity(
    s: Session,
    type: ComponentType,
    attribute: str,
    change: Change,
    values: list[float],
    names: list[str] | None = None,
    where: dict[str, Wanted] | None = None,
    **_: object,
) -> str:
    if where is not None:
        whom = label([Many(type=type, where=where)])
        return f"Start {len(values)} optimizations: {change} {attribute} of {whom}"
    many = "all" if names is None else len(names)
    whom = f"'{names[0]}'" if names and len(names) == 1 else f"{many} of type {type}"
    return f"Start {len(values)} optimizations: {change} {attribute} of {whom}"


@action(summary=name_sensitivity, works_on_draft=False, tell=tell_run)
def run_sensitivity(
    s: Session,
    type: ComponentType,
    attribute: str,
    change: Change,
    values: Annotated[
        list[float],
        Field(
            description="One optimization for each, in the order of a chart. Include "
            "the value that the network has (1 for multiply, 0 for add), to compare "
            "the others with it"
        ),
    ],
    names: Annotated[
        list[str] | None, Field(description="By default all of the type")
    ] = None,
    where: Annotated[
        Where | None, Field(description="Only those that fit, instead of `names`")
    ] = None,
    scenario: Annotated[
        str | None, Field(description="Only in this scenario, by default in all")
    ] = None,
    solver: Solver = "highs",
    options: Options = None,
    wait: Wait = 0,
) -> Run:
    """Optimize once for each value of one input.

    Use it for questions such as how the cost depends on a CO2 limit, or on the cost of
    a technology. The arguments are those of change_many, with several values. The
    network stays as it is, so nothing has to be applied. A run without a solution does
    not stop the others. If another network is being optimized, it is `queued`. Wait as
    with optimize, and then call get_sensitivity. Each run is a case: show_cases chooses
    which `runs` the views show and compare, and show_statistics has the chart `runs`.
    save_network keeps them. A new sensitivity or workflow replaces them: keep one run
    with duplicate_network.
    """
    require_runnable(s.network)
    if scenario is not None and scenario not in s.network.scenarios:
        raise ActionError(f"There is no scenario '{scenario}'.")
    names = named(s.network, type, names, where, scenario)
    setup = sweep.Setup(type, attribute, change, values, names, scenario)
    sweep.check(s.network, setup)
    run = s.start_sweep(setup, chosen(solver, options))
    return until_done(s, run, wait)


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
    """Stop the running optimization, or the one that waits. Earlier results stay."""
    s.cancel_run()
    return {"status": "cancelled"}


@action()
def get_solver_log(s: Session, limit: Annotated[int, Field(ge=1)] = 60) -> SolverLog:
    """Read the last lines that the solver printed, also while it runs."""
    lines = s.solver_log().splitlines()
    return {"lines": lines[-limit:], "total": len(lines)}
