"""Set and choose the scenarios and investment periods of a network."""

import math
from itertools import pairwise
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from gridduet.core import parts
from gridduet.core.grid import ActionError
from gridduet.core.parts import Cases, Parts
from gridduet.core.pathways import FIRST, LAST, NOTE
from gridduet.core.registry import action
from gridduet.core.session import (
    OpenNetwork,
    Session,
    require_cases,
    require_few,
    require_runs,
)


def current(s: Session) -> Parts:
    return s.summary(0)["parts"]


def name_cases(
    s: Session,
    networks: list[int] | None = None,
    runs: list[str] | None = None,
    scenarios: list[str] | None = None,
    expected: bool = False,
    periods: list[int] | None = None,
    total: bool = False,
    difference: parts.Dimension | None = None,
    reference: int | None = None,
) -> str:
    known = s.names()
    if reference is not None and not (networks or runs or scenarios or periods):
        return f"Compare with '{known.get(reference, reference)}'"
    chosen = [
        [f"'{known.get(id_, id_)}'" for id_ in networks or []],
        runs or [],
        [*(scenarios or []), *(["the expected value"] if expected else [])],
        [*map(str, periods or []), *(["all years"] if total else [])],
    ]
    if not any(chosen):
        if runs is not None:
            return "Show the results of the network itself"
        return "Show differences" if difference else "Show the values"
    verb = "Compare" if max(map(len, chosen)) > 1 else "Show"
    return f"{verb} {' in '.join(', '.join(names) for names in chosen if names)}"


@action(summary=name_cases, shows_network=True)
def show_cases(
    s: Session,
    networks: Annotated[
        list[int] | None,
        Field(
            description="Ids of `networks` in get_state. The first one is shown, and "
            "all tools work on it from then on"
        ),
    ] = None,
    runs: Annotated[
        list[str] | None,
        Field(
            description="Names of solved `runs` of `sensitivity` or `workflow` in "
            "get_state. The "
            "first one is shown everywhere and is the reference. An empty list shows "
            "the results of the network itself"
        ),
    ] = None,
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
            description="Show how much each one differs from the `reference`, or from "
            "the first scenario or period. By default the values themselves"
        ),
    ] = None,
    reference: Annotated[
        int | None,
        Field(
            description="Which of `networks` the others are compared with. By default "
            "the one that the first is a copy of, or an earlier run that was kept"
        ),
    ] = None,
) -> Parts:
    """Choose the networks, scenarios and investment periods that the human sees.

    get_state lists them in `networks`. All views and tools show the first of each. With
    more, the statistics compare all of their combinations, see show_statistics. What is
    not given stays as it is. The scenarios and periods apply to each network that has
    them, and a network without any stands for itself. Costs are those of one year in
    the period, without its discounted weight.
    """
    wanted = Cases(
        networks=networks if networks is not None else s.cases.networks,
        runs=s.cases.runs if runs is None else runs,
        scenarios=scenarios or [],
        expected=expected,
        periods=periods or [],
        total=total,
        difference=difference,
        reference=reference if reference is not None else s.cases.reference,
    )
    chosen = [s.require_network(id_) for id_ in dict.fromkeys(wanted.networks)]
    wanted.networks = [document.id for document in chosen]
    require_cases(
        [
            n
            for d in chosen or [s.document]
            for n in (
                d.network,
                s.shown_solved(d),
                d.proposal.network if d.proposal else None,
            )
            if n is not None
        ],
        wanted,
    )
    if runs is not None:
        require_runs(chosen or [s.document], wanted)
    if scenarios is None and not expected:
        wanted.scenarios, wanted.expected = s.cases.scenarios, s.cases.expected
    if periods is None and not total:
        wanted.periods, wanted.total = s.cases.periods, s.cases.total
    if reference is not None and reference not in wanted.networks:
        raise ActionError("The reference has to be one of the compared networks.")
    if wanted.reference not in wanted.networks:
        wanted.reference = None
    if difference is not None and parts.count(wanted)[difference] < 2:
        raise ActionError(f"Choose at least two {difference}s to see a difference.")
    require_few(wanted)
    before = (s.scenario, s.period)
    shown_runs = [s.shown_run(document) for document in s.documents]
    s.cases = wanted
    s.scenario = scenarios[0] if scenarios else s.scenario
    s.period = periods[0] if periods else s.period
    if chosen:
        s.show_network(chosen[0])
    now_shown = [s.shown_run(document) for document in s.documents]
    if (s.scenario, s.period) != before or now_shown != shown_runs:
        s.forget_shown_results()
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


class PathwayOfNetwork(BaseModel):
    """What is not given stays."""

    model_config = ConfigDict(extra="forbid")
    network: Annotated[int, Field(description="From `networks` in get_state")]
    year: Annotated[
        Annotated[int, Field(ge=FIRST, le=LAST)] | None,
        Field(description="That it stands for, or null for none"),
    ] = None
    pathway: Annotated[
        str,
        Field(max_length=100, description="Shared by the networks of other years"),
    ] = ""


def name_pathways(s: Session, networks: list[PathwayOfNetwork]) -> str:
    known = s.names()
    if len(networks) > 1:
        return f"Set the year or the pathway of {len(networks)} networks"
    one = networks[0]
    about = [
        *([f"the year {one.year or 'none'}"] * ("year" in one.model_fields_set)),
        *([f"the pathway '{one.pathway}'"] * ("pathway" in one.model_fields_set)),
    ]
    name = known.get(one.network, one.network)
    return f"Give '{name}' {' and '.join(about) or 'nothing'}"


@action(summary=name_pathways, any_network=True)
def set_pathways(
    s: Session, networks: Annotated[list[PathwayOfNetwork], Field(min_length=1)]
) -> list[OpenNetwork]:
    """Say which year of which pathway each open network stands for.

    This is for a model that has a network of its own for each year. The chart `years`
    of show_statistics then has one line for each pathway, such as an early and a late
    way to cut emissions. At first the names of the networks and their files say it:
    `early_2030` is the year 2030 of `early`. get_state has it in `networks`. Investment
    periods have a year anyway. The file keeps it, and nothing else of the network
    changes. `undo` does not take it back, so set it again instead.
    """
    documents = [s.require_network(one.network) for one in networks]
    known = s.pathways()
    for document, one in zip(documents, networks, strict=True):
        year, name = known[document.id]
        if "year" in one.model_fields_set:
            year = one.year
        if "pathway" in one.model_fields_set:
            name = one.pathway.strip()
        s.note_on(document, NOTE, {"year": year, "name": name})
    return s.summary(0)["networks"]
