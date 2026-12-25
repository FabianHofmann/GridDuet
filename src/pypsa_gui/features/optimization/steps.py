"""Steps that a run can consist of."""

import traceback
from typing import Any

import pypsa

from pypsa_gui.core.overrides import readable
from pypsa_gui.core.runs import StepFailed, step


@step("optimize")
def optimize(
    n: pypsa.Network,
    solver: str = "highs",
    options: dict[str, Any] | None = None,
    linearized_unit_commitment: bool = False,
) -> str:
    """Minimize the total cost."""
    n.sanitize()
    custom = list(n.optimize.overrides)
    names = ", ".join(custom)
    try:
        status, condition = n.optimize(
            solver_name=solver,
            solver_options=options or {},
            linearized_unit_commitment=linearized_unit_commitment,
            multi_investment_periods=n.has_periods,
        )
    except KeyError as error:
        # Linopy looks for a solution that is not there.
        if "solution" not in str(error):
            raise
        raise StepFailed(
            "The solver stopped without a solution. See its log."
        ) from None
    except Exception as error:
        if not custom:
            raise
        # Its data is only read here, such as a parameter that has no values.
        traceback.print_exc()
        raise StepFailed(
            f"Cannot optimize with the custom constraints {names}. {readable(error)}"
        ) from None
    if status != "ok":
        hint = f" The network has custom constraints: {names}." if custom else ""
        raise StepFailed(f"No solution: {condition}.{hint}")
    if condition != "optimal":
        return f"Stopped early ({condition}). Objective: {n.objective:,.2f}"
    return f"Solved. Objective: {n.objective:,.2f}"
