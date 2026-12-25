"""Group, split and filter the statistics of a run, for the charts and the agent."""

from dataclasses import dataclass, replace
from typing import Any, Literal, TypedDict, cast

import numpy as np
import pandas as pd
import pypsa

from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import ActionError, Amount, Json, snapshot_label, to_json
from pypsa_gui.core.refs import Ref
from pypsa_gui.core.session import Selected
from pypsa_gui.features.results import carriers
from pypsa_gui.features.results.facts import (
    GRID,
    Direction,
    Facts,
    Quantity,
    facts,
    first_port,
)
from pypsa_gui.features.results.statistics import main_kind
from pypsa_gui.features.results.tables import Head

MOST_PARTS = 8
"""More colours than this are hard to tell apart, so the smallest are summed up."""
REST = "\0other"
"""The key of what is summed up."""
NEGLIGIBLE = 1e-6
"""Smaller shares of the largest value come from the tolerance of the solver."""
ACCENT = "#c2491d"
PLAIN = {"Demand": "#7d7168", "Line": "#d8cbbb", "Transformer": "#c7b8a5"}
"""Colours for what has no carrier of its own, apart from the grey of the rest."""
STORES = ("Store", "StorageUnit")

Metric = Literal[
    "energy_balance",
    "supply",
    "withdrawal",
    "curtailment",
    "stored_energy",
    "capacity",
    "capacity_added",
    "storage_capacity",
    "capacity_factor",
    "total_cost",
    "capital_cost",
    "fixed_cost",
    "operating_cost",
    "revenue",
    "market_value",
    "price",
]
Theme = Literal["Energy", "Capacity", "Money"]


@dataclass(frozen=True)
class MetricInfo:
    label: str
    theme: Theme
    unit: str
    values: str
    """The attribute of `Facts`."""
    per: str | None = None
    """Another attribute to divide by, after both were summed up."""
    at_buses: bool = False
    """A component has a value at each of its buses, and not only one."""
    types: tuple[str, ...] | None = None
    """The only component types that have it."""
    without: tuple[str, ...] = ()
    """Types that are left out unless the filter names them."""
    never: tuple[str, ...] = ()
    """Types that would need another unit."""
    is_mean: bool = False
    over_time: tuple[Quantity, Direction] | None = None


METRICS: dict[str, MetricInfo] = {
    "energy_balance": MetricInfo(
        "Energy balance",
        "Energy",
        "MWh",
        "balance",
        at_buses=True,
        over_time=("power", "both"),
    ),
    "supply": MetricInfo(
        "Supply",
        "Energy",
        "MWh",
        "supply",
        at_buses=True,
        without=GRID,
        over_time=("power", "supply"),
    ),
    "withdrawal": MetricInfo(
        "Withdrawal",
        "Energy",
        "MWh",
        "withdrawal",
        at_buses=True,
        without=GRID,
        over_time=("power", "withdrawal"),
    ),
    "curtailment": MetricInfo("Curtailment", "Energy", "MWh", "curtailment"),
    "stored_energy": MetricInfo(
        "Stored energy",
        "Energy",
        "MWh",
        "stored",
        types=STORES,
        over_time=("stored", "both"),
    ),
    "capacity": MetricInfo(
        "Capacity", "Capacity", "MW", "capacity", without=GRID, never=("Store",)
    ),
    "capacity_added": MetricInfo(
        "Added capacity",
        "Capacity",
        "MW",
        "capacity_added",
        without=GRID,
        never=("Store",),
    ),
    "storage_capacity": MetricInfo(
        "Storage capacity", "Capacity", "MWh", "storage_capacity", types=STORES
    ),
    "capacity_factor": MetricInfo(
        "Capacity in use",
        "Capacity",
        "%",
        "operation",
        per="capacity",
        without=GRID,
        never=("Store",),
    ),
    "total_cost": MetricInfo("Total cost", "Money", "", "total_cost"),
    "capital_cost": MetricInfo("Capital cost", "Money", "", "capital_cost"),
    "fixed_cost": MetricInfo("Fixed O&M cost", "Money", "", "fixed_cost"),
    "operating_cost": MetricInfo("Operating cost", "Money", "", "operating_cost"),
    "revenue": MetricInfo("Revenue", "Money", "", "revenue", at_buses=True),
    "market_value": MetricInfo(
        "Market value",
        "Money",
        "per MWh",
        "revenue",
        per="operated_energy",
        types=("Generator",),
    ),
    "price": MetricInfo(
        "Price",
        "Money",
        "per MWh",
        "price",
        types=("Bus",),
        is_mean=True,
        over_time=("price", "both"),
    ),
}


class GroupKey(TypedDict):
    key: str
    label: str
    color: str


class Choice(GroupKey):
    components: int


class Grouping(TypedDict):
    key: str
    label: str
    is_place: bool
    """Its groups have a place on the map."""
    values: list[Choice]
    """Empty if there are too many to choose from."""


class MetricChoice(TypedDict):
    key: Metric
    label: str
    theme: Theme
    unit: str
    is_sum: bool
    """Its values can be stacked. Others are means or ratios."""
    over_time: bool


class AnalysisChoices(TypedDict):
    metrics: list[MetricChoice]
    groupings: list[Grouping]
    main_bus_carrier: str
    has_prices: bool


class AnalysisGroup(GroupKey):
    total: Amount
    values: list[Amount]
    """One for each part."""
    place: list[float] | None
    """The mean x and y of its buses, if it is a place."""


class Analysis(Head):
    metric: Metric
    label: str
    unit: str
    is_sum: bool
    total: Amount
    parts: list[GroupKey]
    """What each group is split into. One part without a split."""
    groups: list[AnalysisGroup]
    """The largest first. The last one may sum up the rest."""
    left_out: int
    """The number of groups in the rest."""


class TimePart(GroupKey):
    values: list[Amount]
    mean: Amount


class AnalysisOverTime(Head):
    metric: Metric
    label: str
    unit: str
    is_sum: bool
    positions: list[int]
    """The number of the first snapshot that each value stands for."""
    snapshots: list[str]
    shares: list[float]
    """If sorted: the share of the time in which a part is at least at its value."""
    parts: list[TimePart]


class DayPattern(Head):
    metric: Metric
    label: str
    unit: str
    parts: list[GroupKey]
    """All parts there are, the largest first."""
    part: str | None
    days: list[str]
    """The first day of each column."""
    hours: list[str]
    values: list[list[Amount]]
    """One row for each time of the day."""


Where = dict[str, list[str]]


def groupings(known: Facts) -> dict[str, str]:
    """What rows can be grouped by, with a label."""
    return {
        "carrier": "Technology",
        "type": "Component type",
        "bus_carrier": "Energy carrier",
        **{region: region.replace("_", " ").capitalize() for region in known.regions},
        "bus": "Bus",
        "name": "Component",
    }


def table(known: Facts) -> pd.DataFrame:
    """The rows with the carriers that the user sees.

    Loads and lines often have the carrier of their bus, or none. A chart that calls
    both of them "AC" would add them up.
    """
    rows = known.rows
    if "group" not in rows.attrs:
        carrier = rows.carrier.fillna("").astype(object)
        plain = (carrier == "") | (
            rows.type.isin(("Load", *GRID)) & (carrier == rows.bus_carrier)
        )
        names = rows.type.where(rows.type != "Load", "Demand")
        rows.attrs["group"] = carrier.mask(plain & (rows.type != "Bus"), names)
    return rows.assign(carrier=rows.attrs["group"])


def check(known: Facts, *keys: str | None) -> None:
    names = groupings(known)
    for key in keys:
        if key is not None and key not in names:
            raise ActionError(f"Cannot group by '{key}'. Choose from {list(names)}.")


def pick(
    known: Facts,
    info: MetricInfo,
    where: Where | None,
    chosen: list[Ref] | None,
) -> pd.DataFrame:
    """The rows of a metric that pass the filters.

    A component with one value only, such as a cost, counts once, at the first of its
    buses that passes.
    """
    where = where or {}
    check(known, *where)
    rows = table(known)
    refs = [(ref.type, ref.name) for ref in chosen or []]
    if info.types is not None:
        rows = rows[rows.type.isin(info.types)]
    else:
        named = where.get("type", [])
        hidden = rows.type.isin([t for t in info.without if t not in named])
        hidden &= ~component_of(rows).isin(refs)
        rows = rows[~hidden & ~rows.type.isin(("Bus", *info.never))]
    mask = pd.Series(True, index=rows.index)
    for key, values in where.items():
        mask &= rows[key].isin(values)
    if chosen is not None:
        buses = [ref.name for ref in chosen if ref.type == "Bus"]
        is_chosen = component_of(rows).isin(refs)
        mask &= is_chosen | rows.bus.isin(buses)
    if info.at_buses:
        return rows[mask]
    rows = rows[mask]
    rows = rows[~component_of(rows).duplicated()]
    # The value itself is known for the first port.
    ports = [first_port(known.n, type_) for type_ in rows.type]
    index = pd.MultiIndex.from_arrays(
        [rows.type, rows["name"], ports], names=rows.index.names
    )
    return rows.set_axis(index)


def component_of(rows: pd.DataFrame) -> pd.MultiIndex:
    return cast(pd.MultiIndex, cast(pd.MultiIndex, rows.index).droplevel(["_port"]))


def resolve(metric: str, where: Where | None) -> MetricInfo:
    """The metric as the filter needs it.

    For one kind of bus, capacities are those that reach it: for hydrogen, what an
    electrolysis gives and not what it takes. PyPSA does the same.
    """
    info = METRICS[metric]
    if metric == "capacity" and len((where or {}).get("bus_carrier", [])) == 1:
        return replace(info, values="capacity_at_ports", at_buses=True)
    return info


class Painter:
    """Labels and colours of the groups of one kind."""

    def __init__(self, n: pypsa.Network, colors: pypsa.Network, key: str) -> None:
        self.n, self.colors, self.key = n, colors, key
        self.known = facts(n)

    def __call__(self, names: list[str]) -> list[GroupKey]:
        return [
            {"key": name, "label": self.label(name), "color": color}
            for name, color in zip(names, self.paint(names), strict=True)
        ]

    def label(self, name: str) -> str:
        if name == REST:
            return "Other"
        if self.key in {"carrier", "bus_carrier"}:
            return carriers.label(self.n, "", name) or "No carrier"
        return name or "None"

    def paint(self, names: list[str]) -> list[str]:
        if self.key in {"carrier", "bus_carrier"}:
            found = [
                PLAIN.get(name) or carriers.color(self.colors, name) for name in names
            ]
        elif self.key == "type":
            found = [
                CATALOGUE[name].color if name in CATALOGUE else carriers.OTHER
                for name in names
            ]
        else:
            # The same group keeps its colour with another filter, if colours suffice.
            everything = sorted(set(self.known.rows[self.key].dropna().astype(str)))
            palette = carriers.PALETTE
            order = everything if len(everything) <= len(palette) else names
            place = {name: i for i, name in enumerate(order)}
            found = [palette[place.get(name, 0) % len(palette)] for name in names]
        return [
            carriers.OTHER if name == REST else color
            for name, color in zip(names, found, strict=True)
        ]


def choices(n: pypsa.Network, colors: pypsa.Network) -> AnalysisChoices:
    known = facts(n)
    rows = table(known)
    found: list[Grouping] = []
    for key, label in groupings(known).items():
        is_place = key == "bus" or key in known.regions
        source = rows if key in {"bus_carrier", "bus", *known.regions} else None
        if source is None:
            source = rows[rows.type != "Bus"]
        counts = source.drop_duplicates(["type", "name", key])[key].value_counts()
        values: list[Choice] = []
        if key not in {"bus", "name"}:
            names = [str(name) for name in counts.index]
            values = [
                cast(Choice, {**group, "components": int(count)})
                for group, count in zip(
                    Painter(n, colors, key)(names), counts, strict=True
                )
            ]
            values.sort(key=lambda value: value["label"].lower())
        found.append(
            {"key": key, "label": label, "is_place": is_place, "values": values}
        )
    return {
        "metrics": [
            {
                "key": cast(Metric, key),
                "label": info.label,
                "theme": info.theme,
                "unit": info.unit,
                "is_sum": is_sum(info),
                "over_time": info.over_time is not None,
            }
            for key, info in METRICS.items()
        ],
        "groupings": found,
        "main_bus_carrier": main_kind(n),
        "has_prices": known.has_prices,
    }


def is_sum(info: MetricInfo) -> bool:
    return info.per is None and not info.is_mean


def keep_largest(sizes: pd.Series, most: int) -> dict[str, str]:
    """Names in the order of their size. The smallest ones become the rest."""
    order = [str(name) for name in sizes.sort_values(ascending=False).index]
    if len(order) <= most:
        return {name: name for name in order}
    return {name: name if i < most - 1 else REST for i, name in enumerate(order)}


def analyze(
    n: pypsa.Network,
    colors: pypsa.Network,
    metric: Metric,
    group_by: str,
    split_by: str | None,
    where: Where | None,
    chosen: list[Ref] | None,
    limit: int,
) -> Json:
    known, info = facts(n), resolve(metric, where)
    check(known, group_by, split_by)
    rows = pick(known, info, where, chosen)
    data = pd.DataFrame(
        {
            "group": rows[group_by].fillna("").astype(str),
            "part": rows[split_by].fillna("").astype(str)
            if split_by and is_sum(info)
            else "",
            "value": getattr(known, info.values).reindex(rows.index),
        }
    )
    data["base"] = getattr(known, info.per).reindex(rows.index) if info.per else 1.0
    data = data[data.value.notna()]
    if info.per:
        data = data[data.base.notna()]

    def combined(by: Any) -> Any:
        sums = data.groupby(by)[["value", "base"]].sum()
        if is_sum(info):
            return sums.value
        # A mean, or one sum over the other. Without a base there is no answer.
        return sums.value / sums.base.where(sums.base != 0)

    cells = combined(["group", "part"])
    if is_sum(info):
        # A capacity can be infinite, next to which everything would be negligible.
        finite = cells[np.isfinite(cells)].abs()
        largest = finite.max() if len(finite) else 0.0
        cells = cells[cells.abs() > NEGLIGIBLE * largest]
        data = data[pd.MultiIndex.from_frame(data[["group", "part"]]).isin(cells.index)]
    else:
        data = data[data.group.isin(cells.dropna().index.get_level_values("group"))]
        cells = cells.dropna()
    sizes = cells.abs().groupby(level="group").sum()
    if metric == "energy_balance":
        # Supply before demand, the largest first.
        sizes = cells.groupby(level="group").sum()
    group_of = keep_largest(sizes, limit)
    if metric == "energy_balance" and len(sizes) > limit:
        kept = keep_largest(cells.abs().groupby(level="group").sum(), limit)
        group_of = {name: kept[name] for name in group_of}
    part_of = keep_largest(cells.abs().groupby(level="part").sum(), MOST_PARTS + 1)
    left_out = sum(name == REST for name in group_of.values())
    data["group"] = data.group.map(group_of)
    data["part"] = data.part.map(part_of)
    cells = combined(["group", "part"])
    totals = combined("group")
    names = sorted(dict.fromkeys(group_of.values()), key=lambda name: name == REST)
    parts = sorted(dict.fromkeys(part_of.values()), key=lambda name: name == REST)

    scale = 100.0 if info.unit == "%" else 1.0
    grid = cells.unstack("part").reindex(index=names, columns=parts) * scale
    if is_sum(info):
        grid = grid.fillna(0.0)
    places = locate(n, known, group_by, names)
    whole = combined(np.zeros(len(data))) if len(data) else pd.Series(dtype=float)
    return {
        "metric": metric,
        "label": info.label,
        "unit": info.unit,
        "is_sum": is_sum(info),
        "total": to_json(float(whole.iloc[0]) * scale) if len(whole) else None,
        "parts": Painter(n, colors, split_by)(parts)
        if split_by and is_sum(info)
        else [{"key": "", "label": info.label, "color": ACCENT} for _ in parts],
        "groups": [
            {
                **group,
                "total": to_json(float(totals[group["key"]]) * scale),
                "values": [to_json(v) for v in values],
                "place": places.get(group["key"]),
            }
            for group, values in zip(
                Painter(n, colors, group_by)(names), grid.to_numpy(), strict=True
            )
        ],
        "left_out": left_out,
    }


def locate(
    n: pypsa.Network, known: Facts, key: str, names: list[str]
) -> dict[str, list[float]]:
    if key != "bus" and key not in known.regions:
        return {}
    by = n.buses.index if key == "bus" else n.buses[key]
    places = n.buses[["x", "y"]].groupby(by).mean().dropna()
    return {
        str(name): [float(row.x), float(row.y)]
        for name, row in places.reindex(names).dropna().iterrows()
    }


def series_of(
    n: pypsa.Network,
    metric: Metric,
    split_by: str,
    where: Where | None,
    chosen: list[Ref] | None,
) -> pd.DataFrame:
    """One column for each part, the largest first."""
    known, info = facts(n), METRICS[metric]
    if info.over_time is None:
        available = [key for key, each in METRICS.items() if each.over_time]
        raise ActionError(f"'{metric}' has no values over time. Only {available} do.")
    check(known, split_by)
    rows = pick(known, info, where, chosen)
    parts = rows[split_by].fillna("").astype(str)
    if info.is_mean:
        found = known.over_time(info.over_time[0], parts, info.over_time[1])
        found /= parts.value_counts().reindex(found.columns)
        if not known.has_prices:
            found[:] = np.nan
        order = found.mean().sort_values(ascending=False).index
        return found[order[:MOST_PARTS]]
    # Sorted by energy, which the facts know. Then only the parts that show are summed.
    # What lines take at one end comes out at the other, so only the difference counts.
    energy = getattr(known, info.values).reindex(rows.index).fillna(0.0)
    passed_on = rows.type.isin(GRID)
    sizes = energy.abs().mask(passed_on, 0.0).groupby(parts).sum()
    sizes += energy.where(passed_on, 0.0).groupby(parts).sum().abs()
    part_of = keep_largest(sizes, MOST_PARTS + 1)
    found = known.over_time(info.over_time[0], parts.map(part_of), info.over_time[1])
    order_ = sorted(dict.fromkeys(part_of.values()), key=lambda name: name == REST)
    found = found[order_]
    sizes = found.abs().sum()
    largest = sizes.max() if len(sizes) else 0.0
    return found.loc[:, sizes > NEGLIGIBLE * largest]


def over_time(
    n: pypsa.Network,
    colors: pypsa.Network,
    metric: Metric,
    split_by: str,
    where: Where | None,
    chosen: list[Ref] | None,
    start: int,
    count: int | None,
    points: int,
    is_sorted: bool,
) -> Json:
    if start >= len(n.snapshots):
        raise ActionError(f"There are only {len(n.snapshots)} snapshots.")
    info = METRICS[metric]
    found = series_of(n, metric, split_by, where, chosen)
    window = slice(start, None if count is None else start + count)
    values = found.to_numpy()[window]
    hours = n.snapshot_weightings.objective.to_numpy()[window]
    means = hours @ values / hours.sum()
    first = np.arange(len(hours))
    shares: list[float] = []
    if is_sorted:
        values, shares = duration(values, hours, points)
        first = first[:0]
    elif len(hours) > points:
        size = -(-len(hours) // points)
        first = first[::size]
        weights = np.add.reduceat(hours, first)
        values = np.add.reduceat(values * hours[:, None], first) / weights[:, None]
    first = first + start
    return {
        "metric": metric,
        "label": info.label,
        "unit": time_unit(info),
        "is_sum": is_sum(info),
        "positions": first.tolist(),
        "snapshots": [snapshot_label(n.snapshots[i]) for i in first.tolist()],
        "shares": shares,
        "parts": [
            {
                **part,
                "values": [to_json(v) for v in values[:, i].tolist()],
                "mean": to_json(float(means[i])),
            }
            for i, part in enumerate(Painter(n, colors, split_by)(list(found.columns)))
        ],
    }


def time_unit(info: MetricInfo) -> str:
    is_power = info.over_time is not None and info.over_time[0] == "power"
    return "MW" if is_power else info.unit


def duration(
    values: np.ndarray, hours: np.ndarray, points: int
) -> tuple[np.ndarray, list[float]]:
    """Each column from its highest to its lowest value."""
    count = min(points, len(hours)) if len(hours) > 1 else 1
    shares = np.linspace(0, 1, count)
    result = np.empty((count, values.shape[1]))
    for i in range(values.shape[1]):
        order = np.argsort(-values[:, i], kind="stable")
        reached = np.cumsum(hours[order]) / hours.sum()
        at = np.searchsorted(reached, shares - 1e-9)
        result[:, i] = values[order[np.minimum(at, len(order) - 1)], i]
    return result, shares.tolist()


def day_pattern(
    n: pypsa.Network,
    colors: pypsa.Network,
    metric: Metric,
    split_by: str,
    part: str | None,
    where: Where | None,
    chosen: list[Ref] | None,
    columns: int,
) -> Json:
    if not isinstance(n.snapshots, pd.DatetimeIndex):
        raise ActionError("The snapshots have no dates, so there are no days.")
    info = METRICS[metric]
    found = series_of(n, metric, split_by, where, chosen)
    parts = Painter(n, colors, split_by)(list(found.columns))
    if part is None and len(found.columns):
        part = str(found.columns[0])
    if part is not None and part not in found.columns:
        raise ActionError(f"There is no part '{part}'. Choose from {list(found)}.")
    days = n.snapshots.normalize()
    known_days = days.unique()
    size = -(-len(known_days) // columns)
    column = known_days.get_indexer(days) // size
    rows: list[list[Amount]] = []
    times: list[str] = []
    if part is not None:
        clock = n.snapshots.strftime("%H:%M")
        grid = found[part].groupby([np.asarray(clock), column]).mean().unstack()
        times = [str(time) for time in grid.index]
        rows = [[to_json(v) for v in row] for row in grid.to_numpy().tolist()]
    return {
        "metric": metric,
        "label": info.label,
        "unit": time_unit(info),
        "parts": parts,
        "part": part,
        "days": [str(day.date()) for day in known_days[::size]],
        "hours": times,
        "values": rows,
    }


def members(
    n: pypsa.Network,
    metric: Metric | None,
    where: Where | None,
    chosen: list[Ref] | None,
    groups: Where | None,
) -> list[Selected]:
    """The components behind a mark of a chart.

    `groups` says which mark. It applies after the filters, so that a component is found
    where the chart counted it.
    """
    known = facts(n)
    info = (
        resolve(metric, where)
        if metric
        else MetricInfo("", "Energy", "", "", at_buses=True)
    )
    rows = pick(known, info, where, chosen)
    check(known, *(groups or {}))
    for key, values in (groups or {}).items():
        rows = rows[rows[key].isin(values)]
    rows = rows.drop_duplicates(["type", "name"])
    return [
        {"type": cast(ComponentType, type_), "name": name}
        for type_, name in zip(rows.type, rows.name, strict=True)
    ]
