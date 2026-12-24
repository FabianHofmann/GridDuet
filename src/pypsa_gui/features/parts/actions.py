"""Set and choose the scenarios and investment periods of a network."""

import math
from itertools import pairwise
from typing import Annotated

from pydantic import Field

from pypsa_gui.core import parts
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.parts import Parts
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session


def current(s: Session) -> Parts:
    return s.summary(0)["parts"]


@action(
    summary=lambda s, scenario=None, period=None: (
        "Show " + " and ".join(str(x) for x in (scenario, period) if x is not None)
    )
)
def show_part(
    s: Session, scenario: str | None = None, period: int | None = None
) -> Parts:
    """Choose the scenario and the investment period that all views and tools show.

    get_state lists them in `parts`. Without a value, the choice stays as it is. Costs
    are those of one year in the period, without its discounted weight.
    """
    draft = s.proposal.network if s.proposal else None
    networks = [n for n in (s.network, s.solved, draft) if n is not None]
    if scenario is not None:
        if not any(scenario in n.scenarios for n in networks):
            raise ActionError(f"There is no scenario '{scenario}'.")
        s.scenario = scenario
    if period is not None:
        if not any(period in n.periods for n in networks):
            raise ActionError(f"There is no investment period {period}.")
        s.period = period
    s.results_id += 1
    return current(s)


@action(
    summary=lambda s, weights: f"Set the scenarios {', '.join(weights)}",
    edits_network=True,
)
def set_scenarios(
    s: Session,
    weights: Annotated[
        dict[str, Annotated[float, Field(gt=0, le=1)]],
        Field(min_length=1, description="Probability of each, which add up to 1"),
    ],
) -> Parts:
    """Divide the network into scenarios, or change their probabilities.

    All start with the same values. Give `scenario` when you change values, to do so in
    one of them. An optimization finds the capacities that are best on average. Undo is
    the only way back to a network without scenarios.
    """
    if not math.isclose(sum(weights.values()), 1, abs_tol=1e-5):
        raise ActionError("The probabilities must add up to 1.")
    if any(not name.strip() for name in weights):
        raise ActionError("A scenario needs a name.")
    n = s.network
    if not n.has_scenarios:
        n.set_scenarios(weights)
    elif set(weights) == set(n.scenarios):
        for name, weight in weights.items():
            n.scenario_weightings.loc[name, "weight"] = weight
    else:
        raise ActionError(
            "The network has other scenarios already. You can only change their "
            f"probabilities: {', '.join(n.scenarios)}."
        )
    return {**current(s), "scenarios": parts.scenarios(n)}


@action(
    summary=lambda s, years, **_: f"Set the periods {', '.join(map(str, years))}",
    edits_network=True,
)
def set_investment_periods(
    s: Session,
    years: Annotated[
        list[int], Field(min_length=1, description="First year of each, ascending")
    ],
    last_period_years: Annotated[
        int | None,
        Field(ge=1, description="Length of the last one, by default as the one before"),
    ] = None,
    discount_rate: Annotated[
        float, Field(ge=0, lt=1, description="For example 0.05. Later costs count less")
    ] = 0.0,
) -> Parts:
    """Plan over several years, or change the length and weight of the periods.

    The snapshots and time series are repeated for each period. A component exists from
    its `build_year` for its `lifetime`. Undo is the only way back to a network without
    periods.
    """
    if any(b <= a for a, b in pairwise(years)):
        raise ActionError("The years must be ascending.")
    n = s.network
    if n.has_periods and list(n.periods) != years:
        raise ActionError(
            "The network has other periods already. You can only change their length "
            f"and weight: {', '.join(map(str, n.periods))}."
        )
    if not n.has_periods:
        n.set_investment_periods(years)
    lengths = [b - a for a, b in pairwise(years)]
    lengths.append(last_period_years or (lengths[-1] if lengths else 1))
    for year, length in zip(years, lengths, strict=True):
        start = year - years[0]
        weight = sum((1 + discount_rate) ** -t for t in range(start, start + length))
        n.investment_period_weightings.loc[year, ["objective", "years"]] = [
            weight,
            float(length),
        ]
    return {**current(s), "periods": parts.periods(n)}
