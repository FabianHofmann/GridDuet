"""Group, split and filter statistics, for the charts and the agent.

Most are those of a run. Some describe the inputs, see `inputs.py`.
"""

from dataclasses import replace
from itertools import product
from typing import Any, NotRequired, cast

import numpy as np
import pandas as pd
import pypsa

from gridduet.core.catalogue import ComponentType
from gridduet.core.grid import ActionError, Amount, Json, to_json
from gridduet.core.parts import Dimension
from gridduet.core.refs import Shown
from gridduet.core.session import Selected
from gridduet.core.shapes import has_place
from gridduet.features.results import units
from gridduet.features.results.cases import DIMENSIONS, Comparison, add_up
from gridduet.features.results.facts import Rows
from gridduet.features.results.map_lines import LineValue, MapLines, map_lines
from gridduet.features.results.metrics import (
    LIMIT_PRICE,
    METRICS,
    SIDES,
    Metric,
    MetricInfo,
    Side,
    grows_with_time,
    is_sum,
    weighting_of,
)
from gridduet.features.results.painting import (
    ACCENT,
    MOST_PARTS,
    NEGLIGIBLE,
    REST,
    GroupKey,
    Painter,
    Part,
    keep_largest,
    paint_case,
)
from gridduet.features.results.picking import (
    COMPOSITES,
    Where,
    by_composite,
    by_side,
    check,
    counted,
    pick,
    require_cases,
    resolve,
)
from gridduet.features.results.relative import Per, relation
from gridduet.features.results.tables import Head
from gridduet.features.results.years import CaseYear


class AnalysisGroup(GroupKey):
    case: str
    """Which of several cases it is of. The same group follows for each of them."""
    total: Amount
    """Null if this case has nothing of the group."""
    values: list[Amount]
    """One for each part."""
    place: list[float] | None
    """The mean x and y of its buses, if it is a place."""


class Analysis(Head):
    metric: Metric
    label: str
    unit: str
    other_units: list[str]
    """What is counted in these is left out, because it cannot be added."""
    energy_carriers: list[str]
    """The labels of those with energy in here. A chart may add them up."""
    is_sum: bool
    cases: list[str]
    """The networks, scenarios and periods that it compares, or the one that it
    shows."""
    relative_to: str | None
    """What was subtracted, if these are differences."""
    notes: list[str]
    """What to know about the comparison, such as a network without results."""
    total: Amount
    """Null for several cases, because their sum means nothing, and for prices of
    several energy carriers, because their mean means nothing."""
    totals: list[Amount]
    """One for each of the cases."""
    parts: list[Part]
    """What each group is split into. Without a split one part, or one per side."""
    groups: list[AnalysisGroup]
    """The largest first. The last one may sum up the rest."""
    left_out: int
    """The number of groups in the rest."""
    map_lines: NotRequired[MapLines | None]
    """What connects the places, if it was asked for."""
    second: NotRequired["Analysis | None"]
    """The other statistic of the same map, if it was asked for. It has the same `Head`,
    see `get_analysis`."""
    years: NotRequired[list[CaseYear]]
    """The place of each of the cases over the years, if that was asked for."""


TWO_SIDED = ("energy_balance", "net_balance", "revenue")
"""These give and take, so a circle has a half for each."""
SEVERAL = "Several limits have no price together. Group by component"


def several_limits(
    compared: Comparison, picked: list[tuple[Rows, pd.DataFrame]]
) -> list[int]:
    """The cases with the prices of more than one limit, also in what is subtracted."""
    names = {id(each): set(rows["name"]) for each, rows in picked}
    several = {
        i
        for i, case in enumerate(compared.cases)
        if len(set().union(*(names[id(source.known)] for source in case.sources))) > 1
    }
    # Its reference is subtracted.
    return [
        i for i in range(len(compared.cases)) if {i, compared.reference(i)} & several
    ]


def analyze(
    compared: Comparison,
    colors: pypsa.Network,
    metric: Metric,
    group_by: str,
    split_by: str | None,
    where: Where | None,
    chosen: list[Shown] | None,
    limit: int,
    regions: dict[str, str] | None = None,
    *,
    per: Per | None = None,
    most_parts: int = MOST_PARTS,
    lines: LineValue | None = None,
    lines_by: str | None = None,
    second: Metric | None = None,
) -> Json:
    """Sum up the metric for each group.

    `regions` puts the groups into larger ones, and leaves out those that it lacks.
    """
    if lines_by is not None and lines is None:
        raise ActionError("`lines_by` needs `lines`.")
    if second is not None:
        check_second(metric, second, compared, per)
    info = resolve(metric, where, chosen)
    compared = require_cases(info, compared, group_by, split_by)
    if split_by in DIMENSIONS:
        raise ActionError(
            f"Each {split_by} is a whole and no part of a sum. Use it in `group_by`."
        )
    everywhere = compared.each_network
    dimension = cast(Dimension, group_by) if group_by in DIMENSIONS else None
    key = None if dimension else group_by
    check(everywhere, key, split_by, *(where or {}))
    picked = [
        (each, by_composite(metric, rows, key, split_by))
        for each in compared.sources
        for rows in [
            pick(each, info, where, compared.chosen_in(each, chosen), key, split_by)
        ]
    ]
    found = counted(info, picked)
    split = split_by if is_sum(info) else None
    sums_of = {
        id(each): sum_rows(each, info, rows, key, split)
        for (each, _), rows in zip(picked, found.rows, strict=True)
    }
    data = pd.concat(
        {
            i: add_up(
                [sums_of[id(source.known)] for source in case.sources],
                [source.weight(weighting_of(info)) for source in case.sources],
            )
            for i, case in enumerate(compared.cases)
        },
        names=["case"],
    ).reset_index()
    if regions is not None:
        data = data.assign(group=data.group.map(regions)).dropna(subset=["group"])

    fill = 0.0 if is_sum(info) else None

    def combined(*by: str) -> Any:
        """One row for each group, and one column for each case."""
        whole = data.assign(whole=0)
        sums = whole.groupby([*(by or ["whole"]), "case"])[["value", "base"]].sum()
        values = sums.value
        if not is_sum(info):
            # A mean, or one sum over the other. Without a base there is no answer.
            values = sums.value / sums.base.where(sums.base != 0)
            values = values.dropna()
        if values.empty:
            everything = range(len(compared.cases))
            index = values.reset_index("case").index
            return pd.DataFrame(index=index, columns=everything, dtype=float)
        return values.unstack("case")

    # How large each group is in all cases together.
    raw = combined("group", "part", "side")
    related = relation(per, metric, compared, raw, found.amount, where)

    def finished(values: pd.DataFrame) -> pd.DataFrame:
        return related.finish(compared.subtract(related.prepare(values), fill))

    values = cast(Any, related.prepare(raw))
    cells = compared.subtract(values, fill)
    if is_sum(info):
        # A capacity can be infinite, next to which everything would be negligible.
        finite = values.where(np.isfinite(values)).abs().max(axis=None)
        largest = 0.0 if pd.isna(finite) else finite
        cells = cells[(cells.abs() > NEGLIGIBLE * largest).any(axis=1)]
    # A mean of only one case has no difference, but it counts in the total of its case.
    data = data.merge(cells.index.to_frame(index=False), on=["group", "part", "side"])
    sizes = cells.abs().sum(axis=1).groupby(level="group").sum()
    group_of = keep_largest(sizes, limit)
    if info.values == "balance":
        # Supply before demand, the largest first. What is balanced goes by its size.
        kept = group_of
        sums = cells.sum(axis=1).groupby(level="group").sum()
        sums = sums.mask(sums.abs() < 1e-3 * sizes, 0.0).reindex(list(kept))
        order = sums.sort_values(ascending=False, kind="stable").index
        group_of = {str(name): kept[str(name)] for name in order}
    parts_size = cells.abs().sum(axis=1).groupby(level="part").sum()
    part_of = keep_largest(parts_size, most_parts + 1)
    left_out = sum(name == REST for name in group_of.values())
    data = data.assign(group=data.group.map(group_of), part=data.part.map(part_of))
    names = sorted(dict.fromkeys(group_of.values()), key=lambda name: name == REST)
    kinds = sorted(dict.fromkeys(part_of.values()), key=lambda name: name == REST)
    sides = [side for side in ("", *SIDES) if side in set(data.side)]
    used = set(zip(data.part, data.side, strict=True))
    parts = [(part, side) for side in sides for part in kinds if (part, side) in used]

    cells = finished(combined("group", "part", "side"))
    totals = finished(combined("group"))
    painted = [] if dimension else Painter(everywhere, colors, group_by)(names)
    places = locate(compared, group_by)
    whole = finished(combined())
    # The mean of two limits says nothing.
    counted_in = list(zip([each for each, _ in picked], found.rows, strict=True))
    mixed = several_limits(compared, counted_in) if metric == LIMIT_PRICE else []
    if group_by != "name":
        cells[mixed], totals[mixed] = np.nan, np.nan
    elif metric == LIMIT_PRICE:
        cells[cells.index.get_level_values("group") == REST] = np.nan
        totals[totals.index == REST] = np.nan
    is_mixed = metric == "price" and not found.is_one_energy
    totals_of = [
        None if is_mixed or i in mixed else to_json(float(whole[i].get(0, np.nan)))
        for i in compared.shown
    ]
    groups = []
    shown = compared.shown
    if dimension:
        # The cases of each group stay together.
        keys = [case.of(dimension) for case in compared.cases]
        shown = sorted(shown, key=lambda i: keys.index(keys[i]))
    for (k, name), i in product(enumerate(names), shown):
        group = paint_case(compared, dimension, i) if dimension else painted[k]
        row = [
            cells[i].get((name, *part), np.nan)
            if (name, *part) in cells.index
            else np.nan
            for part in parts
        ]
        total = totals[i].get(name, np.nan)
        groups.append(
            {
                **group,
                "case": compared.label(i, dimension),
                "total": to_json(float(total)),
                "values": [
                    to_json(0.0 if is_sum(info) and pd.isna(v) else float(v))
                    for v in row
                ],
                "place": places.get(name),
            }
        )
    return {
        "metric": metric,
        "label": info.label,
        "unit": related.unit or units.adapt(info.unit, found.amount),
        "other_units": found.others,
        "energy_carriers": found.kinds,
        "is_sum": is_sum(info),
        "cases": compared.names(),
        "relative_to": compared.relative_to,
        "notes": [
            *compared.notes,
            *compared.lent_notes(key, split_by, lines_by, *(where or {})),
            *([SEVERAL] * (bool(mixed) and group_by != "name")),
            *(compared.differing_lengths() if grows_with_time(info) else []),
        ],
        "total": totals_of[0] if len(totals_of) == 1 else None,
        "totals": totals_of,
        "parts": [
            {**look, "side": side or None}
            for look, (_, side) in zip(
                Painter(everywhere, colors, split)([part for part, _ in parts])
                if split
                else [
                    {
                        "key": "",
                        "label": SIDES[cast(Side, side)] if side else info.label,
                        "color": ACCENT,
                    }
                    for _, side in parts
                ],
                parts,
                strict=True,
            )
        ],
        "groups": groups,
        "left_out": left_out,
        "map_lines": map_lines(
            compared,
            lines,
            lines_by,
            group_by,
            places,
            where,
            chosen,
            lambda key, names: Painter(everywhere, colors, key)(names),
        )
        if lines
        else None,
        "second": analyze(
            compared,
            colors,
            second,
            group_by,
            split_by,
            where,
            chosen,
            limit,
            regions,
            most_parts=most_parts,
        )
        if second
        else None,
    }


def check_second(
    metric: Metric, second: Metric, compared: Comparison, per: Per | None
) -> None:
    """Each statistic has one half of the circles, so neither can need both."""
    infos = [METRICS[metric], METRICS[second]]
    if metric == second:
        raise ActionError("`second` must be another statistic than `metric`.")
    if infos[0].source != infos[1].source:
        raise ActionError("Show two statistics of the results, or two of the inputs.")
    for key, info in zip((metric, second), infos, strict=True):
        if not is_sum(info) or key in TWO_SIDED:
            raise ActionError(f"'{key}' does not fit into one half of a circle.")
    if per is not None or compared.difference is not None:
        raise ActionError("Two statistics have no `per` and no `difference`.")


def sum_rows(
    known: Rows,
    info: MetricInfo,
    rows: pd.DataFrame,
    key: str | None,
    split: str | None,
) -> pd.DataFrame:
    """Add up one network, with a second column to divide by."""

    def names(by: str | None) -> Any:
        return rows[by].fillna("").astype(str) if by else ""

    data = pd.DataFrame(
        {
            "group": names(key),
            "part": names(split),
            "side": "",
            "value": getattr(known, info.values).reindex(rows.index),
        },
        index=rows.index,
    )
    data["base"] = getattr(known, info.per).reindex(rows.index) if info.per else 1.0
    if info.by_side:
        flows = by_side(known, rows, data.group + "\0" + data.part)
        data = pd.concat(
            [data.assign(side=side, value=flows[side]) for side in SIDES],
            ignore_index=True,
        )
    data = data.dropna(subset=["value", "base"])
    return data.groupby(["group", "part", "side"])[["value", "base"]].sum()


def locate(compared: Comparison, key: str) -> dict[str, list[float]]:
    """All places, also those that only one of the networks has."""
    found: dict[str, list[float]] = {}
    for known in compared.each_network:
        n = known.n
        if key != "bus" and key not in known.regions:
            continue
        by = n.buses.index.to_series() if key == "bus" else known.regions[key]
        buses = n.buses[["x", "y"]]
        # Often only some buses of a region have a place. The others are at zero, and
        # would pull it there.
        placed = has_place(buses).groupby(by).transform("any")
        buses = buses[has_place(buses) | ~placed]
        places = buses.groupby(by.reindex(buses.index)).mean().dropna()
        for name, row in places.iterrows():
            place = [float(row.x), float(row.y)]
            if found.get(str(name), [0.0, 0.0]) == [0.0, 0.0]:
                found[str(name)] = place
    return found


def members(
    compared: Comparison,
    metric: Metric | None,
    where: Where | None,
    chosen: list[Shown] | None,
    groups: Where | None,
) -> list[Selected]:
    """The components behind a mark of a chart, in any case that it compares.

    `groups` says which mark. It applies after the filters, so that a component is found
    where the chart counted it.
    """
    info = (
        resolve(metric, where, chosen)
        if metric
        else MetricInfo("", "Energy", "", "", at_buses=True)
    )
    marks = dict(groups or {})
    cases = compared.cases
    for dimension in DIMENSIONS:
        wanted = marks.pop(dimension, None)
        if wanted is not None:
            cases = tuple(case for case in cases if case.of(dimension) in wanted)
    if not cases:
        return []
    compared = replace(compared, cases=cases)
    sources = compared.sources
    check(compared.each_network, *marks, *(where or {}))
    picked = [
        (known, pick(known, info, where, compared.chosen_in(known, chosen), *marks))
        for known in sources
    ]
    tables = []
    for known, rows in zip(sources, counted(info, picked).rows, strict=True):
        for key, values in marks.items():
            rows = rows[rows[key].isin(values)]
        if COMPOSITES.keys() & marks.keys():
            # All of its parts, because it is one element.
            rows = known.rows[known.rows.composite.isin(rows.composite)]
        tables.append(rows[["type", "name"]])
    found = pd.concat(tables).drop_duplicates()
    return [
        {"type": cast(ComponentType, type_), "name": name}
        for type_, name in zip(found.type, found.name, strict=True)
    ]
