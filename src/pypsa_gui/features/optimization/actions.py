"""Start an optimization."""

from pypsa_gui.core.registry import action
from pypsa_gui.core.runs import Run, StepPlan
from pypsa_gui.core.session import Session


@action(summary=lambda s: "Start the optimization")
def optimize(s: Session) -> Run:
    """Start the cost optimization with HiGHS and return at once.

    Poll get_state until `optimization.status` is no longer 'running', then call
    get_results.
    """
    return s.start_run([StepPlan("optimize", "Optimization")])
