"""Put cases on an axis of years, with a line for each pathway.

A year is an investment period of a network, or the year of a network that has none. A
pathway is what stays the same from year to year: a network with periods, or several
networks with a year each, in one run and scenario.
"""

from collections.abc import Mapping, Sequence
from typing import TypedDict

import pypsa

from gridduet.core.document import Document
from gridduet.core.grid import ActionError, Json
from gridduet.core.parts import Cases, Dimension, periods
from gridduet.core.pathways import Pathway
from gridduet.features.results.carriers import PALETTE
from gridduet.features.results.cases import TOTAL, Comparison

PATHWAY = "pathway"
"""What the chart over the years is grouped by, as far as nothing else is chosen."""
AS_WELL: tuple[Dimension, ...] = ("run", "scenario")
"""These tell pathways of the same network apart."""
WITHOUT_YEARS = (
    "There is only one year to show. Use a network with several investment periods, or "
    "open one network for each year and say which year it is with set_pathways."
)


class CaseYear(TypedDict):
    """Where the values of one case belong."""

    case: str
    """As in `groups`."""
    year: int
    pathway: str
    network: int
    is_period: bool
    """Its year is an investment period, and not that of the whole network."""


def over_years(
    networks: Mapping[int, pypsa.Network],
    pathways: Mapping[int, Pathway],
    cases: Cases,
    shown: int,
) -> Cases:
    """All that has a year, unless several years were chosen already."""
    found = cases.model_copy(
        update={"total": False, "difference": None, "reference": None}
    )
    chosen = [id_ for id_ in found.networks or [shown] if id_ in networks]
    with_periods = [id_ for id_ in chosen if networks[id_].has_periods]
    years = {
        pathways[id_].year
        for id_ in chosen
        if id_ not in with_periods and pathways[id_].year is not None
    }
    if len(years) < 2 and not with_periods:
        others = [
            id_
            for id_, n in networks.items()
            if id_ not in chosen and (n.has_periods or pathways[id_].year is not None)
        ]
        chosen += others
        with_periods += [id_ for id_ in others if networks[id_].has_periods]
    if with_periods and len(found.periods) < 2:
        every = {
            each["year"] for id_ in with_periods for each in periods(networks[id_])
        }
        found.periods = sorted(every)
    # In the same order whichever is shown, so that the colours stay.
    found.networks = [id_ for id_ in networks if id_ in chosen] or found.networks
    return found


def require_years(
    used: Sequence[Document],
    networks: Mapping[int, pypsa.Network],
    pathways: Mapping[int, Pathway],
    cases: Cases,
) -> list[Document]:
    """Those with a place on the axis, or an error if it would have only one."""
    left, years = [], set()
    for document in used:
        n, year = networks[document.id], pathways[document.id].year
        if n.has_periods:
            known = {each["year"] for each in periods(n)}
            years |= known & set(cases.periods)
        elif year is not None:
            years.add(year)
        else:
            continue
        left.append(document)
    if len(years) < 2:
        raise ActionError(WITHOUT_YEARS)
    return left


def years_of(compared: Comparison, pathways: Mapping[int, Pathway]) -> list[CaseYear]:
    """One for each case that the chart shows, in the same order."""
    names = {
        key: pathways[int(key)].name or compared.title("network", key)
        for key in compared.keys("network")
    }
    is_several = len(set(names.values())) > 1
    found: list[CaseYear] = []
    taken: dict[tuple[str, int], str] = {}
    for i in compared.shown:
        case = compared.cases[i]
        key, period = case.key[0], case.of("period")
        assert period != TOTAL
        others = [
            compared.title(dimension, case.of(dimension))
            for dimension in AS_WELL
            if case.of(dimension) and len(compared.keys(dimension)) > 1
        ]
        year = int(period) if period else pathways[int(key)].year
        assert year is not None
        name = ", ".join([*([names[key]] if is_several or not others else []), *others])
        if taken.setdefault((name, year), key) != key:
            # Two networks with the same year cannot be on the same line.
            name = ", ".join([compared.title("network", key), *others])
        found.append(
            {
                "case": compared.label(i),
                "year": year,
                "pathway": name,
                "network": int(key),
                "is_period": bool(period),
            }
        )
    return found


def by_pathway(answer: Json, years: Sequence[CaseYear]) -> Json:
    """The whole of each case, as the groups of an analysis."""
    names = list(dict.fromkeys(each["pathway"] for each in years))
    groups = [
        {
            "key": each["pathway"],
            "label": each["pathway"],
            "color": PALETTE[names.index(each["pathway"]) % len(PALETTE)],
            "case": each["case"],
            "total": total,
            "values": [total],
            "place": None,
        }
        for each, total in zip(years, answer["totals"], strict=True)
    ]
    if all(total is None for total in answer["totals"]):
        groups = []
    part = {
        "key": "",
        "label": answer["label"],
        "color": groups[0]["color"] if groups else PALETTE[0],
        "side": None,
    }
    return answer | {"groups": groups, "parts": [part], "left_out": 0}
