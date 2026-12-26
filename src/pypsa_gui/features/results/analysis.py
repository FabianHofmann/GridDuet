"""Group, split and filter statistics, for the charts and the agent.

Most are those of a run. Some describe the inputs, see `inputs.py`.
"""

from dataclasses import dataclass, replace
from typing import Any, Literal, TypedDict, cast

import numpy as np
import pandas as pd
import pypsa

from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import ActionError, Amount, Json, snapshot_label, to_json
from pypsa_gui.core.refs import Shown
from pypsa_gui.core.session import Selected, Snapshots, snapshots
from pypsa_gui.features.results import carriers, units
from pypsa_gui.features.results.facts import (
    GRID,
    MONEY,
    Direction,
    Quantity,
    Rows,
    component_of,
    covered,
    first_port,
)
from pypsa_gui.features.results.tables import Head, hours_of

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
    "demand",
    "available_energy",
    "installed_capacity",
    "installed_storage",
    "expansion_limit",
    "availability",
    "marginal_cost",
    "investment_cost",
    "installed_cost",
]
Source = Literal["results", "inputs"]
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
    by_end: bool = False
    """A component has one value, which depends on the bus where it counts."""
    types: tuple[str, ...] | None = None
    """The only component types that have it."""
    without: tuple[str, ...] = ()
    """Types that are left out unless the filter names them."""
    never: tuple[str, ...] = ()
    """Types that would need another unit."""
    is_mean: bool = False
    over_time: tuple[Quantity, Direction] | None = None
    source: Source = "results"
    group_by: str = "carrier"
    """What to group by if nothing is chosen."""
    note: str = ""
    """What a chart must say about it."""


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
    "demand": MetricInfo(
        "Demand",
        "Energy",
        "MWh",
        "demand",
        types=("Load",),
        over_time=("demand", "both"),
        source="inputs",
        # Most networks have a single technology of loads.
        group_by="bus",
    ),
    "available_energy": MetricInfo(
        "Available energy",
        "Energy",
        "MWh",
        "available",
        types=("Generator",),
        over_time=("available", "both"),
        source="inputs",
        note="without unlimited capacities",
    ),
    "installed_capacity": MetricInfo(
        "Installed capacity",
        "Capacity",
        "MW",
        "installed",
        without=GRID,
        never=("Store",),
        source="inputs",
        note="without unlimited capacities",
    ),
    "installed_storage": MetricInfo(
        "Storage capacity",
        "Capacity",
        "MWh",
        "installed_storage",
        types=STORES,
        source="inputs",
        note="without unlimited capacities",
    ),
    "expansion_limit": MetricInfo(
        "Expansion limit",
        "Capacity",
        "MW",
        "expansion_limit",
        without=GRID,
        never=("Store",),
        source="inputs",
        note="only what can expand",
    ),
    "availability": MetricInfo(
        "Availability",
        "Capacity",
        "%",
        "availability",
        types=("Generator",),
        is_mean=True,
        over_time=("availability", "both"),
        source="inputs",
        note="mean of the components, without those that are always available",
    ),
    "marginal_cost": MetricInfo(
        "Marginal cost",
        "Money",
        "per MWh",
        "marginal_cost",
        is_mean=True,
        over_time=("marginal_cost", "both"),
        source="inputs",
        note="mean of the components",
    ),
    "investment_cost": MetricInfo(
        "Investment cost",
        "Money",
        "per MW",
        "investment_cost",
        without=GRID,
        never=("Store",),
        is_mean=True,
        source="inputs",
        note="mean of what can expand, of links for what they take",
    ),
    "installed_cost": MetricInfo(
        "Cost of installed capacity",
        "Money",
        "",
        "installed_cost",
        source="inputs",
        note="without unlimited capacities",
    ),
}
INPUT_METRICS = [key for key, info in METRICS.items() if info.source == "inputs"]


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
    group_by: str
    """What suits it best."""
    by_composite: bool
    """Whether a composite has one value of it."""
    note: str


class AnalysisChoices(TypedDict):
    metrics: list[MetricChoice]
    groupings: list[Grouping]
    has_prices: bool
    snapshots: Snapshots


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
    other_units: list[str]
    """What is counted in these is left out, because it cannot be added."""
    energy_carriers: list[str]
    """The labels of those with energy in here. A chart may add them up."""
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
    other_units: list[str]
    energy_carriers: list[str]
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


Where = dict[str, list[str]]
CROSSING = {"balance", "supply", "withdrawal", "revenue", "price"}
"""Of a composite, these are only what it exchanges with the rest of the network."""
BY_COMPOSITE = {
    *("energy_balance", "supply", "withdrawal", "revenue"),
    *("total_cost", "capital_cost", "fixed_cost", "operating_cost", "installed_cost"),
}
"""The metrics of a composite as a whole. The capacities of its parts do not add up."""


def groupings(known: Rows) -> dict[str, str]:
    """What rows can be grouped by, with a label."""
    return {
        "carrier": "Technology",
        "type": "Component type",
        "bus_carrier": "Energy carrier",
        **{region: region.replace("_", " ").capitalize() for region in known.regions},
        "bus": "Bus",
        "name": "Component",
        **({"composite": "Composite"} if (known.rows.composite != "").any() else {}),
    }


def table(known: Rows) -> pd.DataFrame:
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


def check(known: Rows, *keys: str | None) -> None:
    names = groupings(known)
    for key in keys:
        if key is not None and key not in names:
            raise ActionError(f"Cannot group by '{key}'. Choose from {list(names)}.")


def by_composite(metric: str, rows: pd.DataFrame, *keys: str | None) -> pd.DataFrame:
    """Only composites, each as one element, if the rows are grouped by them."""
    if "composite" not in keys:
        return rows
    if metric not in BY_COMPOSITE:
        raise ActionError(
            f"The parts of a composite have no common '{metric}'. Group by name."
        )
    return rows[rows.composite != ""]


def pick(
    known: Rows,
    info: MetricInfo,
    where: Where | None,
    chosen: list[Shown] | None,
    *keys: str | None,
) -> pd.DataFrame:
    """The rows of a metric that pass the filters.

    A component with one value only, such as a cost, counts once, at the first of its
    buses that passes. With the group or filter `composite`, each is one element here,
    too. So a line that connects it to the network brings what the composite supplies.
    """
    where = where or {}
    check(known, *where)
    rows = table(known)
    refs = [(ref.type, ref.name) for ref in chosen or []]
    composites = [ref.name for ref in chosen or [] if ref.type == "Composite"]
    as_one = "composite" in {*keys, *where} and info.values in CROSSING
    if info.types is not None:
        rows = rows[rows.type.isin(info.types)]
    else:
        named = where.get("type", [])
        hidden = rows.type.isin([t for t in info.without if t not in named])
        names = component_of(rows)
        hidden &= ~names.isin(refs) | names.isin(between_chosen_buses(rows, chosen))
        hidden &= ~rows.composite.isin(composites)
        if as_one:
            hidden &= ~rows.crosses
        rows = rows[~hidden & ~rows.type.isin(("Bus", *info.never))]
    mask = pd.Series(True, index=rows.index)
    for key, values in where.items():
        mask &= rows[key].isin(values)
    if as_one:
        mask &= rows.crosses | (rows.composite == "")
    if chosen is not None:
        mask &= covered(rows, chosen, whole=info.values not in CROSSING)
    rows = rows[mask]
    if info.at_buses:
        return with_input(known, info, rows)
    rows = rows[~component_of(rows).duplicated()]
    if info.by_end:
        return with_input(known, info, rows)
    # The value itself is known for the first port.
    port_of = {type_: first_port(known.n, type_) for type_ in rows.type.unique()}
    ports = [port_of[type_] for type_ in rows.type]
    index = pd.MultiIndex.from_arrays(
        [rows.type, rows["name"], ports], names=rows.index.names
    )
    return with_input(known, info, rows.set_axis(index))


def with_input(known: Rows, info: MetricInfo, rows: pd.DataFrame) -> pd.DataFrame:
    """Many components do not have such an input, and are not behind a mark either."""
    if info.source == "results":
        return rows
    return rows[getattr(known, info.values).reindex(rows.index).notna()]


def between_chosen_buses(
    rows: pd.DataFrame, chosen: list[Shown] | None
) -> pd.MultiIndex:
    """Components with all of their buses in a selection, as in an energy carrier.

    The buses alone and with all that is attached to them must show the same.
    """
    names = component_of(rows)
    buses = [ref.name for ref in chosen or [] if ref.type == "Bus"]
    kinds = [ref.name for ref in chosen or [] if ref.type == "Carrier"]
    is_outside = ~(rows.bus.isin(buses) | rows.bus_carrier.isin(kinds))
    return cast(pd.MultiIndex, names.difference(names[is_outside]))


def resolve(metric: str, where: Where | None, chosen: list[Shown] | None) -> MetricInfo:
    """The metric as the filter needs it.

    For one kind of bus, capacities are those that reach it: for hydrogen, what an
    electrolysis gives and not what it takes. PyPSA does the same. For a selection, a
    component still counts only once, at the first of its buses that is in there.
    """
    info = METRICS[metric]
    ends = {
        "capacity": ("capacity_at_ports", "capacity_by_end"),
        "installed_capacity": ("installed_at_ports", "installed_by_end"),
        "expansion_limit": ("limit_at_ports", "limit_by_end"),
    }
    if metric not in ends:
        return info
    at_ports, by_end = ends[metric]
    if len((where or {}).get("bus_carrier", [])) == 1:
        return replace(info, values=at_ports, at_buses=True)
    if chosen is not None:
        return replace(info, values=by_end, by_end=True)
    return info


@dataclass(frozen=True)
class Counted:
    """The rows of a metric that can be added up, and what they count."""

    rows: pd.DataFrame
    amount: str
    others: list[str]
    """What the rows that were left out count."""
    kinds: list[str]
    """The energy carriers of the rows, if these are amounts of energy."""


def counted(known: Rows, info: MetricInfo, rows: pd.DataFrame) -> Counted:
    """Leave out what has another unit, such as tonnes among MWh.

    Money can be added up anyway. A share, such as the capacity in use, has no unit.
    """
    if units.adapt(info.unit, "") == info.unit:
        return Counted(rows, units.ENERGY, [], [])
    values = getattr(known, info.values).reindex(rows.index)
    amounts = known.rows.unit.reindex(rows.index).fillna(units.ENERGY)
    used = amounts[values.notna() & (values != 0)]
    amount = units.preferred(used if len(used) else amounts)
    others = sorted(set(used) - {amount})
    kinds: list[str] = []
    if info.theme == "Energy":
        shown = rows.bus_carrier.reindex(used.index[used == amount])
        kinds = [carriers.label(known.n, "", kind) for kind in sorted(set(shown))]
    return Counted(rows[amounts == amount], amount, others, kinds)


class Painter:
    """Labels and colours of the groups of one kind."""

    def __init__(self, known: Rows, colors: pypsa.Network, key: str) -> None:
        self.n, self.colors, self.key = known.n, colors, key
        self.known = known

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


def choices(
    known: Rows,
    colors: pypsa.Network,
    source: Source = "results",
) -> AnalysisChoices:
    rows = table(known)
    found: list[Grouping] = []
    for key, label in groupings(known).items():
        is_place = key == "bus" or key in known.regions
        counted = rows
        if key not in {"bus_carrier", "bus", *known.regions}:
            counted = rows[rows.type != "Bus"]
        counts = counted.drop_duplicates(["type", "name", key])[key].value_counts()
        values: list[Choice] = []
        if key not in {"bus", "name", "composite"}:
            names = [str(name) for name in counts.index]
            values = [
                cast(Choice, {**group, "components": int(count)})
                for group, count in zip(
                    Painter(known, colors, key)(names), counts, strict=True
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
                "group_by": info.group_by,
                "by_composite": key in BY_COMPOSITE,
                "note": info.note,
            }
            for key, info in METRICS.items()
            if info.source == source
        ],
        "groupings": found,
        "has_prices": known.has_prices,
        "snapshots": snapshots(known.n),
    }


def is_sum(info: MetricInfo) -> bool:
    return info.per is None and not info.is_mean


def scale_of(info: MetricInfo) -> float:
    return 100.0 if info.unit == "%" else 1.0


def keep_largest(sizes: pd.Series, most: int) -> dict[str, str]:
    """Names in the order of their size. The smallest ones become the rest."""
    order = [str(name) for name in sizes.sort_values(ascending=False).index]
    if len(order) <= most:
        return {name: name for name in order}
    return {name: name if i < most - 1 else REST for i, name in enumerate(order)}


def analyze(
    known: Rows,
    colors: pypsa.Network,
    metric: Metric,
    group_by: str,
    split_by: str | None,
    where: Where | None,
    chosen: list[Shown] | None,
    limit: int,
) -> Json:
    info = resolve(metric, where, chosen)
    check(known, group_by, split_by)
    picked = pick(known, info, where, chosen, group_by, split_by)
    picked = by_composite(metric, picked, group_by, split_by)
    found = counted(known, info, picked)
    rows = found.rows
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

    scale = scale_of(info)
    grid = cells.unstack("part").reindex(index=names, columns=parts) * scale
    if is_sum(info):
        grid = grid.fillna(0.0)
    places = locate(known, group_by, names)
    whole = combined(np.zeros(len(data))) if len(data) else pd.Series(dtype=float)
    return {
        "metric": metric,
        "label": info.label,
        "unit": units.adapt(info.unit, found.amount),
        "other_units": found.others,
        "energy_carriers": found.kinds,
        "is_sum": is_sum(info),
        "total": to_json(float(whole.iloc[0]) * scale) if len(whole) else None,
        "parts": Painter(known, colors, split_by)(parts)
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
                Painter(known, colors, group_by)(names), grid.to_numpy(), strict=True
            )
        ],
        "left_out": left_out,
    }


def locate(known: Rows, key: str, names: list[str]) -> dict[str, list[float]]:
    n = known.n
    if key != "bus" and key not in known.regions:
        return {}
    by = n.buses.index if key == "bus" else n.buses[key]
    places = n.buses[["x", "y"]].groupby(by).mean().dropna()
    return {
        str(name): [float(row.x), float(row.y)]
        for name, row in places.reindex(names).dropna().iterrows()
    }


def series_of(
    known: Rows,
    metric: Metric,
    split_by: str,
    where: Where | None,
    chosen: list[Shown] | None,
) -> tuple[pd.DataFrame, Counted]:
    """One column for each part, the largest first, and what was counted."""
    info = METRICS[metric]
    if info.over_time is None:
        available = [key for key, each in METRICS.items() if each.over_time]
        raise ActionError(f"'{metric}' has no values over time. Only {available} do.")
    check(known, split_by)
    picked = pick(known, info, where, chosen, split_by)
    picked = by_composite(metric, picked, split_by)
    measured = counted(known, info, picked)
    rows = measured.rows
    parts = rows[split_by].fillna("").astype(str)
    if info.is_mean:
        found = known.over_time(info.over_time[0], parts, info.over_time[1])
        found /= parts.value_counts().reindex(found.columns)
        if metric == "price" and not known.has_prices:
            found[:] = np.nan
        order = found.mean().sort_values(ascending=False).index
        return found[order[:MOST_PARTS]], measured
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
    return found.loc[:, sizes > NEGLIGIBLE * largest], measured


def over_time(
    known: Rows,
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
    n = known.n
    if start >= len(n.snapshots):
        raise ActionError(f"There are only {len(n.snapshots)} snapshots.")
    info = METRICS[metric]
    found, measured = series_of(known, metric, split_by, where, chosen)
    window = slice(start, None if count is None else start + count)
    values = found.to_numpy()[window] * scale_of(info)
    hours = hours_of(n, is_price=metric in MONEY).to_numpy()[window]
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
        "unit": units.adapt(time_unit(info), measured.amount),
        "other_units": measured.others,
        "energy_carriers": measured.kinds,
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
            for i, part in enumerate(
                Painter(known, colors, split_by)(list(found.columns))
            )
        ],
    }


def time_unit(info: MetricInfo) -> str:
    is_power = info.over_time and info.over_time[0] in {"power", "demand", "available"}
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
    known: Rows,
    colors: pypsa.Network,
    metric: Metric,
    split_by: str,
    part: str | None,
    where: Where | None,
    chosen: list[Shown] | None,
    columns: int,
) -> Json:
    n = known.n
    if not isinstance(n.snapshots, pd.DatetimeIndex):
        raise ActionError("The snapshots have no dates, so there are no days.")
    info = METRICS[metric]
    found, measured = series_of(known, metric, split_by, where, chosen)
    parts = Painter(known, colors, split_by)(list(found.columns))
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


def members(
    known: Rows,
    metric: Metric | None,
    where: Where | None,
    chosen: list[Shown] | None,
    groups: Where | None,
) -> list[Selected]:
    """The components behind a mark of a chart.

    `groups` says which mark. It applies after the filters, so that a component is found
    where the chart counted it.
    """
    info = (
        resolve(metric, where, chosen)
        if metric
        else MetricInfo("", "Energy", "", "", at_buses=True)
    )
    rows = counted(known, info, pick(known, info, where, chosen, *(groups or {}))).rows
    check(known, *(groups or {}))
    for key, values in (groups or {}).items():
        rows = rows[rows[key].isin(values)]
    if "composite" in (groups or {}):
        # All of its parts, because it is one element.
        rows = known.rows[known.rows.composite.isin(rows.composite)]
    rows = rows.drop_duplicates(["type", "name"])
    return [
        {"type": cast(ComponentType, type_), "name": name}
        for type_, name in zip(rows.type, rows.name, strict=True)
    ]
