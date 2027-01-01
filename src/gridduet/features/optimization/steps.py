"""Steps that a run can consist of."""

import traceback
from typing import Any

import pypsa

from gridduet.core import grouping, settings, sweep
from gridduet.core.grid import ActionError
from gridduet.core.overrides import readable
from gridduet.core.runs import OUTCOMES, StepFailed, step
from gridduet.features.optimization.outcomes import (
    Outcome,
    outcomes,
    without_effect,
)
from gridduet.features.optimization.rolling import count_windows, roll

MEANING = {
    "infeasible": " The demand and all limits cannot be met at the same time.",
    "unbounded": " The cost can fall without an end, for example because something "
    "with a negative cost has no limit.",
}


@step("optimize")
def optimize(
    n: pypsa.Network,
    solver: str = "highs",
    options: dict[str, Any] | None = None,
    overrides: list[dict[str, Any]] | None = None,
) -> str:
    """Minimize the total cost, with the settings of the network.

    `overrides` count only for this run, beside those of the network.
    """
    n.sanitize()
    custom = [*n.optimize.overrides, *(["those of the stage"] if overrides else [])]
    names = ", ".join(custom)
    grouping.forget(n)
    try:
        groups, windows = settings.groups(n), settings.windows(n)
    except ActionError as error:
        raise StepFailed(str(error)) from None
    arguments = {
        "solver_name": solver,
        "solver_options": options or {},
        **settings.arguments(n),
        "overrides": overrides,
    }
    inputs = None
    if groups is not None:
        before = len(groups.rows)
        print(f"Grouped {before} snapshots into {len(groups.first)}", flush=True)
        inputs = grouping.shrink(n, groups)
        # It has only the chosen ones now.
        arguments["snapshots"] = None
    chosen = arguments["snapshots"]
    many = len(n.snapshots if chosen is None else chosen)
    if windows is not None and count_windows(many, *windows) == 1:
        # It is the same as all at once, where storage can still be a cycle.
        windows = None
    found: list[Outcome] | None = None
    missing = 0.0
    try:
        if windows is None:
            status, condition = n.optimize(
                multi_investment_periods=n.has_periods, **arguments
            )
        else:
            condition, found, missing = roll(n, *windows, **arguments)
            status = "ok"
    except StepFailed:
        raise
    except KeyError as error:
        # Linopy looks for a solution that is not there.
        if "solution" not in str(error):
            raise
        raise StepFailed(
            "The solver stopped without a solution. See its log."
        ) from None
    except Exception as error:
        if "assigned costs" in str(error):
            raise StepFailed(
                "Nothing in the network has a cost yet, so there is nothing to "
                "minimize. Give a generator a marginal cost."
            ) from None
        if not custom:
            raise
        # Its data is only read here, such as a parameter that has no values.
        traceback.print_exc()
        raise StepFailed(
            f"Cannot optimize with the custom constraints {names}. {readable(error)}"
        ) from None
    if status != "ok":
        hint = f" The network has custom constraints: {names}." if custom else ""
        raise StepFailed(f"No solution: {condition}.{MEANING.get(condition, '')}{hint}")
    try:
        found = outcomes(n) if found is None else found
    except Exception:
        # The results count more than what is said about them.
        traceback.print_exc()
        found = []
    n.meta = {**n.meta, OUTCOMES: found}
    if groups is not None and inputs is not None:
        grouping.expand(n, inputs, groups)
    idle = without_effect(found)
    note = f". No effect: {', '.join(idle)}" if idle else ""
    if missing > 1:
        note += f". Storage ends lower than it started, by {missing:,.0f} in total"
    if condition != "optimal":
        return f"Stopped early ({condition}). Objective: {n.objective:,.2f}{note}"
    return f"Solved. Objective: {n.objective:,.2f}{note}"


@step("sensitivity")
def sensitivity(
    n: pypsa.Network,
    solver: str = "highs",
    options: dict[str, Any] | None = None,
    **setup: Any,
) -> str:
    """Optimize with another value of one input."""
    what = sweep.Setup(**setup)
    sweep.apply(n, what, what.values[0])
    return optimize(n, solver, options)
