"""Steps that a run can consist of."""

from typing import Any

import pypsa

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
    if status != "ok":
        raise StepFailed(f"No solution: {condition}.")
    if condition != "optimal":
        return f"Stopped early ({condition}). Objective: {n.objective:,.2f}"
    return f"Solved. Objective: {n.objective:,.2f}"
