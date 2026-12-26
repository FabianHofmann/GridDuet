"""Set and choose the scenarios and investment periods of a network."""

import math
from itertools import pairwise
from typing import Annotated

from pydantic import Field

from pypsa_gui.core import parts
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.parts import Cases, Parts
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session, require_cases, require_few


def current(s: Session) -> Parts:
    return s.summary(0)["parts"]


def name_cases(
    s: Session,
    scenarios: list[str] | None = None,
    expected: bool = False,
    periods: list[int] | None = None,
    total: bool = False,
    **_: object,
) -> str:
    names = [*(scenarios or []), *(["the expected value"] if expected else [])]
    years = [*map(str, periods or []), *(["all years"] if total else [])]
    verb = "Compare" if max(len(names), len(years)) > 1 else "Show"
    return f"{verb} {' in '.join(', '.join(x) for x in (names, years) if x)}"


@action(summary=name_cases)
def show_cases(
    s: Session,
    scenarios: Annotated[
        list[str] | None,
        Field(description="The first one is shown everywhere and is the reference"),
    ] = None,
    expected: Annotated[
        bool,
        Field(
            description="Only in the statistics: also the mean of all scenarios, "
            "weighted by their probability. Alone, with an empty `scenarios`"
        ),
    ] = False,
    periods: Annotated[
        list[int] | None, Field(description="The first year of each, like `scenarios`")
    ] = None,
    total: Annotated[
        bool,
        Field(
            description="Only in the statistics: also the sum of all periods, energy "
            "times their years and money with their weights in the objective"
        ),
    ] = False,
    difference: Annotated[
        parts.Dimension | None,
        Field(
            description="Show how much each one differs from the first scenario, or "
            "from the first period. By default the values themselves"
        ),
    ] = None,
) -> Parts:
    """Choose the scenarios and investment periods that the human sees.

    get_state lists them in `parts`. All views and tools show the first scenario and the
    first period. With more of them, the statistics compare all pairs, see
    show_statistics. Without `scenarios` and `expected`, the scenarios stay as they are,
    and so do the periods. Costs are those of one year in the period, without its
    discounted weight.
    """
    draft = s.proposal.network if s.proposal else None
    networks = [n for n in (s.network, s.solved, draft) if n is not None]
    wanted = Cases(
        scenarios=scenarios or [],
        expected=expected,
        periods=periods or [],
        total=total,
        difference=difference,
    )
    require_cases(networks, wanted)
    before = (s.scenario, s.period)
    if scenarios is None and not expected:
        wanted.scenarios, wanted.expected = s.cases.scenarios, s.cases.expected
    if periods is None and not total:
        wanted.periods, wanted.total = s.cases.periods, s.cases.total
    if difference is not None and parts.count(wanted)[difference] < 2:
        raise ActionError(f"Choose at least two {difference}s to see a difference.")
    require_few(wanted)
    s.cases = wanted
    s.scenario = scenarios[0] if scenarios else s.scenario
    s.period = periods[0] if periods else s.period
    if (s.scenario, s.period) != before:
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
