"""Statistics over time: as a series, sorted, or by the time of the day."""

from collections.abc import Sequence
from typing import Any, cast

import numpy as np
import pandas as pd
import pypsa

from gridduet.core.grid import ActionError, Amount, Json, snapshot_label, to_json
from gridduet.core.parts import Dimension
from gridduet.core.refs import Shown
from gridduet.features.results import units
from gridduet.features.results.cases import DIMENSIONS, Comparison, add_up
from gridduet.features.results.facts import GRID, MONEY, Facts, Quantity, Rows
from gridduet.features.results.metrics import (
    METRICS,
    SIDES,
    Metric,
    is_sum,
    scale_of,
    time_unit,
)
from gridduet.features.results.painting import (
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
    Counted,
    Where,
    by_composite,
    by_side,
    check,
    counted,
    passes_on,
    pick,
    require_cases,
)
from gridduet.features.results.tables import Head, hours_of


class TimePart(Part):
    case: str
    """Which of several cases it is of. The same part follows for each of them."""
    values: list[Amount]
    mean: Amount


class AnalysisOverTime(Head):
    metric: Metric
    label: str
    unit: str
    other_units: list[str]
    energy_carriers: list[str]
    is_sum: bool
    cases: list[str]
    """The networks, scenarios and periods that it compares, or the one that it
    shows."""
    relative_to: str | None
    """What was subtracted, if these are differences."""
    notes: list[str]
    """What to know about the comparison, such as a network without results."""
    positions: list[int]
    """The number of the first snapshot that each value stands for."""
    snapshots: list[str]
    mean_of: int
    """How many snapshots each value is the mean of."""
    hours_each: Amount
    """How many hours those are, or None if not all values have as many."""
    left_out: int
    """The number of parts that are not among `parts`. A sum has them in the rest."""
    shares: list[float]
    """If sorted: the share of the time in which a part is at least at its value."""
    parts: list[TimePart]


class DayPattern(Head):
    metric: Metric
    label: str
    unit: str
    other_units: list[str]
    energy_carriers: list[str]
    parts: list[GroupKey]
    """All parts there are, the largest first."""
    part: str | None
    days: list[str]
    """The first day of each column."""
    hours: list[str]
    values: list[list[Amount]]
    """One row for each time of the day."""


def series_by_side(
    known: Rows, quantity: Quantity, rows: pd.DataFrame, marks: pd.Series, names: Any
) -> pd.DataFrame:
    """The time series of `by_side`, with a column for each side and name."""
    passing = passes_on(rows, marks)
    supply = known.over_time(quantity, names[~passing], "supply")
    withdrawal = -known.over_time(quantity, names[~passing], "withdrawal")
    if passing.any():
        lost = known.over_time(quantity, names[passing])
        supply = supply.add(lost.clip(lower=0), fill_value=0.0)
        withdrawal = withdrawal.add(lost.clip(upper=0), fill_value=0.0)
    return pd.concat({"supply": supply, "withdrawal": withdrawal}, axis=1)


def series_of(
    compared: Comparison,
    metric: Metric,
    split_by: str,
    where: Where | None,
    chosen: list[Shown] | None,
) -> tuple[list[Any], list[pd.DataFrame], Counted, int]:
    """The parts, the largest first, their series in each case, what was counted, and
    the number of parts that are left out.

    A part is a name, or a side and a name if the metric has sides.
    """
    info = METRICS[metric]
    if info.over_time is None:
        available = [key for key, each in METRICS.items() if each.over_time]
        raise ActionError(f"'{metric}' has no values over time. Only {available} do.")
    key = None if split_by in DIMENSIONS else split_by
    check(compared.each_network, key, *(where or {}))
    picked = [
        (each, by_composite(metric, rows, key))
        for each in compared.sources
        for rows in [pick(each, info, where, compared.chosen_in(each, chosen), key)]
    ]
    measured = counted(info, picked)
    parts = [
        rows[key].fillna("").astype(str) if key else pd.Series("", index=rows.index)
        for rows in measured.rows
    ]
    networks = list(zip(compared.sources, measured.rows, parts, strict=True))
    part_of: dict[str, str] = {}
    if not info.is_mean:
        # Sorted by energy, which the facts know. Then only the parts that show are
        # summed. What lines take at one end comes out at the other, so only the
        # difference counts.
        sizes = pd.Series(dtype=float)
        for known, rows, names in networks:
            if info.by_side:
                flows = by_side(known, rows, names).fillna(0.0)
                size = flows.abs().sum(axis=1).groupby(names).sum()
            else:
                energy = getattr(known, info.values).reindex(rows.index).fillna(0.0)
                passed_on = rows.type.isin(GRID)
                size = energy.abs().mask(passed_on, 0.0).groupby(names).sum()
                size += energy.where(passed_on, 0.0).groupby(names).sum().abs()
            sizes = size if sizes.empty else sizes.add(size, fill_value=0.0)
        part_of = keep_largest(sizes, MOST_PARTS + 1)
    series, counts = {}, {}
    for known, rows, names in networks:
        shown = names if info.is_mean else names.map(part_of)
        quantity, direction = info.over_time
        if info.by_side:
            series[id(known)] = series_by_side(known, quantity, rows, names, shown)
            continue
        found = known.over_time(quantity, shown, direction)
        if info.is_mean:
            # Divided by the number of components below, also for the expected value.
            number = names.value_counts().reindex(found.columns).to_frame().T
            counts[id(known)] = number.reset_index(drop=True).astype(float)
            if metric == "price" and not known.has_prices:
                found[:] = np.nan
        series[id(known)] = found
    cases = [
        add_up(
            [series[id(source.known)] for source in case.sources],
            [source.probability for source in case.sources],
        )
        for case in compared.cases
    ]
    if info.is_mean:
        for i, case in enumerate(compared.cases):
            number = add_up(
                [counts[id(source.known)] for source in case.sources],
                [source.probability for source in case.sources],
            )
            cases[i] = cases[i] / number.iloc[0]
    everything = pd.concat(cases)
    if info.is_mean:
        sizes = everything.mean()
        if metric == "price":
            # The highest prices are often those of what hardly anyone buys.
            sizes = traded(networks).reindex(sizes.index, fill_value=0.0)
        sizes = sizes.sort_values(ascending=False, kind="stable")
        order: list[Any] = [str(name) for name in sizes.index[:MOST_PARTS]]
        left_out = len(sizes) - len(order)
    else:
        left_out = sum(name == REST for name in part_of.values())
        amounts = everything.abs().sum()
        largest = amounts.max() if len(amounts) else 0.0
        kept = sorted(dict.fromkeys(part_of.values()), key=lambda name: name == REST)
        order = [
            name
            for name in (
                [(side, name) for side in SIDES for name in kept]
                if info.by_side
                else kept
            )
            if amounts.get(name, 0.0) > NEGLIGIBLE * largest
        ]
    fill = np.nan if info.is_mean else 0.0
    return (
        order,
        [
            each.reindex(
                columns=pd.MultiIndex.from_tuples(order, names=["side", "part"])
                if info.by_side
                else order,
                fill_value=fill,
            ).set_axis(case.known.n.snapshots)
            for each, case in zip(cases, compared.cases, strict=True)
        ],
        measured,
        left_out,
    )


def traded(networks: Sequence[tuple[Rows, pd.DataFrame, pd.Series]]) -> pd.Series:
    """The energy that all buses of each part take and give, in all networks."""
    found = []
    for known, rows, names in networks:
        flows = cast(Facts, known).balance.abs().groupby(known.rows.bus).sum()
        found.append(rows.bus.map(flows).fillna(0.0).groupby(names).sum())
    return pd.concat(found).groupby(level=0).sum()


def has_same_times(compared: Comparison) -> bool:
    """The periods can have snapshots of different years, but as many and as long."""
    weightings = [known.n.snapshot_weightings.to_numpy() for known in compared.sources]
    return all(np.array_equal(weightings[0], each) for each in weightings[1:])


def differing_times(compared: Comparison) -> list[str]:
    """What stands at the same place of a chart can be of another day."""
    first: dict[str, pd.Index] = {}
    for case in compared.cases:
        times = case.known.n.snapshots
        if not first.setdefault(case.of("period"), times).equals(times):
            return ["The networks have different dates, those of the first are shown"]
    return []


def over_time(
    compared: Comparison,
    colors: pypsa.Network,
    metric: Metric,
    split_by: str,
    where: Where | None,
    chosen: list[Shown] | None,
    start: int,
    count: int | None,
    points: int,
    is_sorted: bool,
) -> Json:
    n = compared.known.n
    if start >= len(n.snapshots):
        raise ActionError(f"There are only {len(n.snapshots)} snapshots.")
    info = METRICS[metric]
    compared = require_cases(info, compared, split_by, over_time=True)
    is_same = has_same_times(compared)
    if not is_same and not (is_sorted and compared.difference is None):
        raise ActionError(
            "The snapshots of the cases differ, so they cannot be compared over time. "
            "Compare their totals or sorted values, or show one of them."
        )
    names, cases, measured, left_out = series_of(
        compared, metric, split_by, where, chosen
    )
    shown = compared.shown
    # One column for each part in each case.
    tables = [
        cases[i].to_numpy()
        if (first := compared.reference(i)) is None
        else cases[i].to_numpy() - cases[first].to_numpy()
        for i in shown
    ]
    window = slice(start, None if count is None else start + count)
    tables = [table[window] * scale_of(info) for table in tables]
    lengths = [
        hours_of(compared.cases[i].known.n, is_price=metric in MONEY).to_numpy()[window]
        for i in shown
    ]
    if not all(map(len, lengths)):
        raise ActionError("Some of the cases have no snapshot there.")

    def side_by_side(tables: list[np.ndarray]) -> np.ndarray:
        return np.stack(tables, axis=2).reshape(len(tables[0]), -1)

    means = side_by_side(
        [
            (hours @ table / hours.sum())[None, :]
            for table, hours in zip(tables, lengths, strict=True)
        ]
    )[0]
    hours = lengths[0]
    first_of = np.arange(len(hours))
    shares: list[float] = []
    mean_of, hours_each = 1, None
    if is_sorted:
        # What is taken is negative. Its peak comes first, too.
        rises = [
            info.by_side and compared.difference is None and name[0] == "withdrawal"
            for name in names
        ]
        fewest = min(points, *map(len, lengths))
        shares = np.linspace(0, 1, fewest).tolist()
        values = side_by_side(
            [
                duration(table, hours, shares, rises)
                for table, hours in zip(tables, lengths, strict=True)
            ]
        )
        first_of = first_of[:0]
    else:
        values = side_by_side(tables)
        if len(hours) > points:
            mean_of = -(-len(hours) // points)
            first_of = first_of[::mean_of]
            weights = np.add.reduceat(hours, first_of)
            # The last value can stand for fewer snapshots.
            if len(weights) < 3 or np.allclose(weights[:-1], weights[0]):
                hours_each = float(weights[0])
            values = (
                np.add.reduceat(values * hours[:, None], first_of) / weights[:, None]
            )
    first_of = first_of + start
    dimension = cast(Dimension, split_by) if split_by in DIMENSIONS else None
    sides = [name[0] if info.by_side else None for name in names]
    keys = [name[1] if info.by_side else name for name in names]
    painted = (
        [] if dimension else Painter(compared.each_network, colors, split_by)(keys)
    )
    parts = [
        (
            {
                **(paint_case(compared, dimension, i) if dimension else painted[k]),
                "side": sides[k],
            },
            i,
        )
        for k in range(len(names))
        for i in shown
    ]
    return {
        "metric": metric,
        "label": info.label,
        "unit": units.adapt(time_unit(info), measured.amount),
        "other_units": measured.others,
        "energy_carriers": measured.kinds,
        # Scenarios and periods are no parts of anything.
        "is_sum": is_sum(info) and dimension is None,
        "cases": compared.names(),
        "relative_to": compared.relative_to,
        "notes": [
            *compared.notes,
            *compared.lent_notes(split_by, *(where or {})),
            *([] if is_sorted else differing_times(compared)),
        ],
        "positions": first_of.tolist(),
        "snapshots": [snapshot_label(n.snapshots[i]) for i in first_of.tolist()],
        "mean_of": mean_of,
        "hours_each": hours_each,
        "left_out": left_out,
        "shares": shares,
        "parts": [
            {
                **part,
                "case": compared.label(i, dimension),
                "values": [to_json(v) for v in values[:, column].tolist()],
                "mean": to_json(float(means[column])),
            }
            for column, (part, i) in enumerate(parts)
        ],
    }


def duration(
    values: np.ndarray, hours: np.ndarray, shares: list[float], rises: list[bool]
) -> np.ndarray:
    """Each column from its highest to its lowest value, at these shares of the time.

    Those that rise start with their lowest one.
    """
    result = np.empty((len(shares), values.shape[1]))
    for i in range(values.shape[1]):
        column = values[:, i] if rises[i] else -values[:, i]
        order = np.argsort(column, kind="stable")
        reached = np.cumsum(hours[order]) / hours.sum()
        at = np.searchsorted(reached, np.asarray(shares) - 1e-9)
        result[:, i] = values[order[np.minimum(at, len(order) - 1)], i]
    return result


def day_pattern(
    compared: Comparison,
    colors: pypsa.Network,
    metric: Metric,
    split_by: str,
    part: str | None,
    where: Where | None,
    chosen: list[Shown] | None,
    columns: int,
) -> Json:
    compared = require_cases(METRICS[metric], compared, over_time=True)
    if len(compared.cases) > 1 or split_by in DIMENSIONS:
        raise ActionError("A day pattern shows one case at a time.")
    n = compared.known.n
    if not isinstance(n.snapshots, pd.DatetimeIndex):
        raise ActionError("The snapshots have no dates, so there are no days.")
    if METRICS[metric].by_side:
        # A pattern has one value at a time.
        metric = "net_balance"
    info = METRICS[metric]
    names, (found,), measured, _ = series_of(compared, metric, split_by, where, chosen)
    parts = Painter(compared.each_network, colors, split_by)(names)
    if part is None and names:
        part = names[0]
    if part is not None and part not in found.columns:
        raise ActionError(f"There is no part '{part}'. Choose from {names}.")
    days = n.snapshots.normalize()
    known_days = days.unique()
    size = -(-len(known_days) // columns)
    column = known_days.get_indexer(days) // size
    rows: list[list[Amount]] = []
    times: list[str] = []
    if part is not None:
        clock = n.snapshots.strftime("%H:%M")
        # Some days stand for more days than others.
        hours = hours_of(n, is_price=metric in MONEY)
        # Unknown prices count neither in the sum nor in the hours.
        hours = hours.where(found[part].notna())
        cells = [np.asarray(clock), column]
        sums = (found[part] * hours).groupby(cells).sum(min_count=1)
        grid = (sums / hours.groupby(cells).sum()).unstack()
        grid *= scale_of(info)
        times = [str(time) for time in grid.index]
        rows = [[to_json(v) for v in row] for row in grid.to_numpy().tolist()]
    return {
        "metric": metric,
        "label": info.label,
        "unit": units.adapt(time_unit(info), measured.amount),
        "other_units": measured.others,
        "energy_carriers": measured.kinds,
        "parts": parts,
        "part": part,
        "days": [str(day.date()) for day in known_days[::size]],
        "hours": times,
        "values": rows,
    }
