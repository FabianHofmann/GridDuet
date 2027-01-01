"""Lines of a map: how much flows between two places, or how much could."""

from collections.abc import Callable
from typing import Literal, TypedDict, cast

import numpy as np
import pandas as pd

from gridduet.core.grid import ActionError, Amount, to_json
from gridduet.core.refs import Shown
from gridduet.features.results import units
from gridduet.features.results.cases import Comparison, add_up
from gridduet.features.results.facts import Facts, Rows, covered
from gridduet.features.results.painting import MOST_PARTS, GroupKey, keep_largest
from gridduet.features.results.picking import EXCEPT, Where, check, passing, table

LineValue = Literal["flow", "capacity"]
KEYS = ["from", "to", "kind", "energy"]
ENERGY = "bus_carrier"
APART = ("bus", "name", "composite")
"""Groups with more values than lines can have colours."""


class MapLine(TypedDict):
    start: list[float]
    """The energy goes from here."""
    end: list[float]
    kind: str
    """The key of one of the `kinds`."""
    label: str
    color: str
    value: Amount


class MapLines(TypedDict):
    unit: str
    by: str
    """What the colours of the lines stand for, as in `group_by`."""
    kinds: list[GroupKey]
    lines: list[MapLine]


def map_lines(
    compared: Comparison,
    what: LineValue,
    by: str | None,
    place: str,
    places: dict[str, list[float]],
    where: Where | None,
    chosen: list[Shown] | None,
    paint: Callable[[str, list[str]], list[GroupKey]],
) -> MapLines:
    """All connections of a kind and an energy carrier between two places are one line.

    The kind is that energy carrier, or any other group, such as the technology.
    Of the filters, only that for energy carriers counts, because the others are about
    what the places have.
    """
    if not isinstance(compared.known, Facts):
        raise ActionError("`lines` are only for statistics of the results.")
    by = by or ENERGY
    if by in APART:
        raise ActionError(f"Lines have no colours for each {by}. Try `carrier`.")
    check(compared.each_network, by)
    filters = {
        key: values
        for key, values in (where or {}).items()
        if key.removeprefix(EXCEPT) == ENERGY
    }
    tables = {
        id(each): connections(
            cast(Facts, each),
            what,
            by,
            place,
            filters,
            compared.chosen_in(each, chosen),
        )
        for each in compared.sources
    }
    everything = pd.concat(tables.values())
    amount = units.preferred(everything.amount)
    if by != ENERGY:
        finite = everything[np.isfinite(everything.value)]
        sizes = finite.value.abs().groupby(finite.kind).sum()
        kept = keep_largest(sizes, MOST_PARTS + 1)
        tables = {
            id_: found.assign(kind=found.kind.map(kept).fillna(found.kind))
            for id_, found in tables.items()
        }
    by_case = {
        i: add_up(
            [
                found[found.amount == amount].groupby(KEYS)[["value"]].sum()
                for source in case.sources
                for found in [tables[id(source.known)]]
            ],
            [
                source.weight("years") if what == "flow" else source.probability
                for source in case.sources
            ],
        ).value
        for i, case in enumerate(compared.cases)
    }
    values = compared.subtract(pd.DataFrame(by_case), 0.0)
    shown = values[compared.shown[0]].dropna()
    # Nothing on a map can be as wide as an infinite capacity.
    shown = shown[np.isfinite(shown)]
    most = shown.abs().max()
    lines: list[MapLine] = []
    keys = list(dict.fromkeys(shown[shown.abs() > 1e-6 * most].index.unique("kind")))
    kinds = {kind["key"]: kind for kind in paint(by, keys)}
    if "" in kinds and any(by in known.regions for known in compared.each_network):
        kinds[""]["label"] = "Between several"
    shown = shown[shown.abs() > 1e-6 * most]
    energies = list(shown.index.unique("energy"))
    names = {one["key"]: one["label"] for one in paint(ENERGY, energies)}
    tells_energy = by != ENERGY and len(names) > 1
    for (start, end, kind, energy), value in shown.items():
        if start not in places or end not in places:
            continue
        # A flow the other way round. A smaller capacity stays negative.
        ends = [end, start] if what == "flow" and value < 0 else [start, end]
        between = " to " if what == "capacity" else " → "
        lines.append(
            {
                "start": places[ends[0]],
                "end": places[ends[1]],
                "kind": kind,
                "label": ", ".join(
                    [
                        between.join(ends),
                        kinds[kind]["label"],
                        *([names[energy]] if tells_energy else []),
                    ]
                ),
                "color": kinds[kind]["color"],
                "value": to_json(abs(value) if what == "flow" else float(value)),
            }
        )
    lines.sort(key=lambda line: abs(float(cast(float, line["value"]))))
    unit = "MWh" if what == "flow" else "MW"
    # The widest first, as in the key of a chart.
    used = dict.fromkeys(line["kind"] for line in reversed(lines))
    return {
        "unit": units.adapt(unit, amount),
        "by": by,
        "kinds": [kinds[kind] for kind in used],
        "lines": lines,
    }


def connections(
    known: Facts,
    what: LineValue,
    by: str,
    place: str,
    filters: Where,
    chosen: list[Shown] | None,
) -> pd.DataFrame:
    """Each branch between two buses of one energy carrier at different places."""
    rows = table(cast(Rows, known))
    mask = passing(rows, filters) & rows.type.isin(known.n.branch_components)
    if chosen is not None:
        mask &= covered(rows, chosen)
    rows = rows[mask]
    # A branch can have a label of its own, but it goes from bus to bus.
    if place != "bus":
        labels = known.regions.get(place, pd.Series(dtype=object))
        rows = rows.assign(**{place: rows.bus.map(labels).astype(object).fillna("")})
    first, last = (rows[rows.port == port] for port in ("0", "1"))
    both = first.merge(last, on=["type", "name"], suffixes=("", "_1"))
    ends = both[[place, f"{place}_1"]].astype(str)
    both = both.assign(low=ends.min(axis=1), high=ends.max(axis=1))
    both = both[(both.low != both.high) & (both.bus_carrier == both.bus_carrier_1)]
    index = pd.MultiIndex.from_arrays([both.type, both["name"], both.port])
    if what == "flow":
        # What a branch takes at its first end goes to the other one.
        value = -known.balance.reindex(index).to_numpy()
        value = value * (both[place] == both.low).map({True: 1, False: -1}).to_numpy()
    else:
        value = known.capacity.where(~known.is_reversed, 0.0).reindex(index).to_numpy()
    # Between two labels, such as two countries, it has none.
    other = both.get(f"{by}_1", both[by])
    kind = both[by].where(both[by] == other, "")
    return pd.DataFrame(
        {
            "from": both.low.to_numpy(object),
            "to": both.high.to_numpy(object),
            "kind": kind.fillna("").astype(str).to_numpy(object),
            "energy": both.bus_carrier.to_numpy(object),
            "amount": both.unit.to_numpy(object),
            "value": value,
        }
    ).dropna()
