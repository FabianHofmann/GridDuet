"""The solver options that a run accepts.

Only those listed here. Linopy and the solvers also have options that write or delete
files, which an agent must not reach without the human.
"""

from pypsa_gui.core.grid import ActionError

Option = str | int | float | bool

SWITCH = ("off", "choose", "on")
OPTIONS: dict[str, dict[str, type | tuple[str, ...]]] = {
    "highs": {
        "time_limit": float,
        "mip_rel_gap": float,
        "mip_abs_gap": float,
        "threads": int,
        "solver": ("choose", "simplex", "ipm", "ipx", "hipo", "pdlp"),
        "presolve": SWITCH,
        "parallel": SWITCH,
        "run_crossover": SWITCH,
        "primal_feasibility_tolerance": float,
        "dual_feasibility_tolerance": float,
        "ipm_optimality_tolerance": float,
        "pdlp_optimality_tolerance": float,
        "mip_feasibility_tolerance": float,
        "kkt_tolerance": float,
        "random_seed": int,
        "simplex_strategy": int,
        "user_objective_scale": int,
        "user_bound_scale": int,
    },
    "gurobi": {
        "TimeLimit": float,
        "MIPGap": float,
        "MIPGapAbs": float,
        "Threads": int,
        "Method": int,
        "Crossover": int,
        "Presolve": int,
        "BarConvTol": float,
        "BarHomogeneous": int,
        "FeasibilityTol": float,
        "OptimalityTol": float,
        "IntFeasTol": float,
        "NumericFocus": int,
        "MIPFocus": int,
        "Seed": int,
        "AggFill": int,
        "PreDual": int,
    },
}


def check(solver: str, options: dict[str, Option]) -> dict[str, Option]:
    """The options as the solver needs them, or an error that says what is wrong."""
    known = OPTIONS.get(solver, {})
    return {name: convert(solver, known, name, options[name]) for name in options}


def convert(
    solver: str,
    known: dict[str, type | tuple[str, ...]],
    name: str,
    value: Option,
) -> Option:
    if not known:
        raise ActionError(f"Options are only supported for {' and '.join(OPTIONS)}.")
    kind = known.get(name)
    if kind is None:
        raise ActionError(
            f"The option '{name}' is not supported for {solver}. "
            f"Supported are {', '.join(known)}."
        )
    if isinstance(kind, tuple):
        if value not in kind:
            raise ActionError(f"'{name}' must be one of {', '.join(kind)}.")
        return value
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ActionError(f"'{name}' needs a number, got {value!r}.")
    if kind is int and value != int(value):
        raise ActionError(f"'{name}' needs a whole number, got {value!r}.")
    return int(value) if kind is int else float(value)
