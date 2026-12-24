"""Steps that a run can consist of."""

import pypsa

from pypsa_gui.core.runs import StepFailed, step


@step("optimize")
def optimize(n: pypsa.Network) -> str:
    """Minimize the total cost with HiGHS."""
    n.sanitize()
    status, condition = n.optimize(solver_name="highs")
    if status != "ok":
        raise StepFailed(f"No solution: {condition}.")
    return f"Solved. Objective: {n.objective:,.2f}"
