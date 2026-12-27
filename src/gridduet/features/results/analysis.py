"""Group, split and filter statistics, for the charts and the agent.

Most are those of a run. Some describe the inputs, see `inputs.py`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import product
from typing import Any, Literal, TypedDict, cast

import numpy as np
import pandas as pd
import pypsa

from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import ActionError, Amount, Json, snapshot_label, to_json
from gridduet.core.groups import COMPOSITE, COMPOSITE_TYPE, KIND
from gridduet.core.parts import Dimension
from gridduet.core.refs import Shown
from gridduet.core.session import Selected, Snapshots, snapshots
from gridduet.features.results import carriers, units
from gridduet.features.results.cases import (
    DIMENSIONS,
    Comparison,
    Weighting,
    add_up,
)
from gridduet.features.results.facts import (
    GRID,
    MONEY,
    Direction,
    Facts,
    Quantity,
    Rows,
    component_of,
    covered,
    first_port,
)
from gridduet.features.results.tables import Head, hours_of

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

Side = Literal["supply", "withdrawal"]
SIDES: dict[Side, str] = {"supply": "Supply", "withdrawal": "Withdrawal"}

Metric = Literal[
    "energy_balance",
    "net_balance",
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
    split_by: str | None = None
    """What bars are split by if nothing is chosen. Other charts group by it then."""
    by_side: bool = False
    """Supply and withdrawal stand side by side, and do not cancel out."""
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
        # Each bar is then a balance of its own.
        group_by="bus_carrier",
        split_by="carrier",
        by_side=True,
    ),
    "net_balance": MetricInfo(
        "Net balance",
        "Energy",
        "MWh",
        "balance",
        at_buses=True,
        over_time=("power", "both"),
        note="supply minus withdrawal",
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
    is_case: bool
    """It compares scenarios or periods, which are no parts of a sum."""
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
    split_by: str | None
    """What suits bars best, if they have the best group. Else, group by it."""
    by_composite: bool
    """Whether a composite has one value of it."""
    adds_up_over_periods: bool
    """Whether the sum of all periods means anything."""
    note: str


class AnalysisChoices(TypedDict):
    metrics: list[MetricChoice]
    groupings: list[Grouping]
    has_prices: bool
    snapshots: Snapshots


class Part(GroupKey):
    side: Side | None
    """Of an energy balance: whether it is supplied or withdrawn, which is negative.
    The same part can follow for the other side."""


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
    """Null for several cases, because their sum means nothing."""
    totals: list[Amount]
    """One for each of the cases."""
    parts: list[Part]
    """What each group is split into. Without a split one part, or one per side."""
    groups: list[AnalysisGroup]
    """The largest first. The last one may sum up the rest."""
    left_out: int
    """The number of groups in the rest."""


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
    *("energy_balance", "net_balance", "supply", "withdrawal", "revenue"),
    *("total_cost", "capital_cost", "fixed_cost", "operating_cost", "installed_cost"),
}
"""The metrics of a composite as a whole. The capacities of its parts do not add up."""


COMPOSITES = {COMPOSITE: "Composite", KIND: "Composite type"}
"""Groups in which each composite is one element."""


def groupings(networks: Sequence[Rows]) -> dict[str, str]:
    """What rows can be grouped by, with a label. All networks must know the region."""
    regions = [
        region
        for region in networks[0].regions
        if all(region in known.regions for known in networks[1:])
    ]
    has_composites = any((known.rows.composite != "").any() for known in networks)
    return {
        "carrier": "Technology",
        "type": "Component type",
        "bus_carrier": "Energy carrier",
        **{region: region.replace("_", " ").capitalize() for region in regions},
        "bus": "Bus",
        "name": "Component",
        **(COMPOSITES if has_composites else {}),
    }


def table(known: Rows) -> pd.DataFrame:
    """The rows with the carriers that the user sees."""
    return known.rows.assign(carrier=known.shown_carrier)


def check(networks: Sequence[Rows], *keys: str | None) -> None:
    names = groupings(networks)
    for key in keys:
        if key is not None and key not in names:
            raise ActionError(f"Cannot group by '{key}'. Choose from {list(names)}.")


def by_composite(metric: str, rows: pd.DataFrame, *keys: str | None) -> pd.DataFrame:
    """Only composites, each as one element, if the rows are grouped by them."""
    if not COMPOSITES.keys() & set(keys):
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
    buses that passes. With `composite` or `composite_type` as a group or filter, each
    composite is one element here, too. So a line that connects it to the network brings
    what the composite supplies.
    """
    where = where or {}
    rows = table(known)
    refs = [(ref.type, ref.name) for ref in chosen or []]
    composites = [ref.name for ref in chosen or [] if ref.type == "Composite"]
    as_one = bool(COMPOSITES.keys() & {*keys, *where}) and info.values in CROSSING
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


def compares_composites(
    networks: Sequence[Rows], metric: str, chosen: Sequence[Shown] | None
) -> bool:
    """Several composites are compared with each other, if the results know any."""
    refs = chosen or []
    are_composites = all(ref.type == COMPOSITE_TYPE for ref in refs)
    is_known = metric in BY_COMPOSITE and COMPOSITE in groupings(networks)
    return len(refs) > 1 and are_composites and is_known


def usual_groups(
    metric: str,
    chart: str,
    group_by: str | None,
    split_by: str | None,
    are_composites: bool = False,
) -> tuple[str, str | None]:
    """How a chart is grouped and split, as far as nothing is chosen.

    The GUI does the same in `usual.ts`.
    """
    info = METRICS[metric]
    if group_by is not None:
        return group_by, split_by
    if chart == "map":
        return "bus", split_by
    if are_composites and split_by != COMPOSITE:
        return COMPOSITE, split_by
    if chart == "bars" and split_by is None:
        return info.group_by, info.split_by
    if split_by is not None and split_by == info.split_by:
        return info.group_by, split_by
    return info.split_by or info.group_by, split_by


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

    rows: list[pd.DataFrame]
    """Those of each network."""
    amount: str
    others: list[str]
    """What the rows that were left out count."""
    kinds: list[str]
    """The energy carriers of the rows, if these are amounts of energy."""


def counted(info: MetricInfo, picked: list[tuple[Rows, pd.DataFrame]]) -> Counted:
    """Leave out what has another unit, such as tonnes among MWh.

    Money can be added up anyway. A share, such as the capacity in use, has no unit.
    All networks count the same, so that they can be compared.
    """
    tables = [rows for _, rows in picked]
    if units.adapt(info.unit, "") == info.unit:
        return Counted(tables, units.ENERGY, [], [])
    amounts, used = [], []
    for known, rows in picked:
        values = getattr(known, info.values).reindex(rows.index)
        amounts.append(known.rows.unit.reindex(rows.index).fillna(units.ENERGY))
        used.append(amounts[-1][values.notna() & (values != 0)])
    everything = pd.concat(used)
    amount = units.preferred(everything if len(everything) else pd.concat(amounts))
    others = sorted(set(everything) - {amount})
    kinds: list[str] = []
    if info.theme == "Energy":
        shown = {
            kind
            for rows, each in zip(tables, used, strict=True)
            for kind in rows.bus_carrier.reindex(each.index[each == amount])
        }
        n = picked[0][0].n
        kinds = [carriers.label(n, "", kind) for kind in sorted(shown)]
    kept = [rows[a == amount] for rows, a in zip(tables, amounts, strict=True)]
    return Counted(kept, amount, others, kinds)


class Painter:
    """Labels and colours of the groups of one kind."""

    def __init__(
        self, networks: Sequence[Rows], colors: pypsa.Network, key: str
    ) -> None:
        self.networks, self.colors, self.key = networks, colors, key

    def owner(self, carrier: str, first: Sequence[pypsa.Network] = ()) -> pypsa.Network:
        """The first network that has the carrier."""
        ns = [*first, *(known.n for known in self.networks)]
        return next((n for n in ns if carrier in n.carriers.index), ns[0])

    def __call__(self, names: list[str]) -> list[GroupKey]:
        return [
            {"key": name, "label": self.label(name), "color": color}
            for name, color in zip(names, self.paint(names), strict=True)
        ]

    def label(self, name: str) -> str:
        if name == REST:
            return "Other"
        if self.key in {"carrier", "bus_carrier"}:
            return carriers.label(self.owner(name), "", name) or "No carrier"
        return name or "None"

    def paint(self, names: list[str]) -> list[str]:
        if self.key in {"carrier", "bus_carrier"}:
            found = [
                PLAIN.get(name) or carriers.color(self.owner(name, [self.colors]), name)
                for name in names
            ]
        elif self.key == "type":
            found = [
                CATALOGUE[name].color if name in CATALOGUE else carriers.OTHER
                for name in names
            ]
        else:
            # The same group keeps its colour with another filter, if colours suffice.
            everything = sorted(
                {
                    str(name)
                    for known in self.networks
                    for name in known.rows[self.key].dropna().unique()
                }
            )
            palette = carriers.PALETTE
            order = everything if len(everything) <= len(palette) else names
            place = {name: i for i, name in enumerate(order)}
            found = [palette[place.get(name, 0) % len(palette)] for name in names]
        return [
            carriers.OTHER if name == REST else color
            for name, color in zip(names, found, strict=True)
        ]


def choices(
    networks: Sequence[Rows],
    colors: pypsa.Network,
    source: Source = "results",
    dimensions: Sequence[Dimension] = (),
) -> AnalysisChoices:
    known, names_of = networks[0], groupings(networks)
    rows = pd.concat([table(each) for each in networks], ignore_index=True)
    found: list[Grouping] = []
    for key, label in names_of.items():
        is_place = key == "bus" or key in known.regions
        counted = rows
        if key not in {"bus_carrier", "bus", *known.regions}:
            counted = rows[rows.type != "Bus"]
        counts = counted.drop_duplicates(["type", "name", key])[key].value_counts()
        values: list[Choice] = []
        if key not in {"bus", "name", "composite"}:
            if key == KIND:
                counts = counts.drop("", errors="ignore")
            names = [str(name) for name in counts.index]
            values = [
                cast(Choice, {**group, "components": int(count)})
                for group, count in zip(
                    Painter(networks, colors, key)(names), counts, strict=True
                )
            ]
            values.sort(key=lambda value: value["label"].lower())
        found.append(
            {
                "key": key,
                "label": label,
                "is_place": is_place,
                "is_case": False,
                "values": values,
            }
        )
    for dimension in dimensions:
        found.append(
            {
                "key": dimension,
                "label": DIMENSIONS[dimension],
                "is_place": False,
                "is_case": True,
                "values": [],
            }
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
                "split_by": info.split_by,
                "by_composite": key in BY_COMPOSITE,
                "adds_up_over_periods": adds_up_over_periods(info),
                "note": info.note,
            }
            for key, info in METRICS.items()
            if info.source == source
        ],
        "groupings": found,
        "has_prices": any(each.has_prices for each in networks),
        "snapshots": snapshots(known.n),
    }


def is_sum(info: MetricInfo) -> bool:
    return info.per is None and not info.is_mean


def adds_up_over_periods(info: MetricInfo) -> bool:
    """Energy and money flow each year, but a capacity or a store just stays there.

    Means and ratios have a mean over all periods.
    """
    return not is_sum(info) or (info.theme != "Capacity" and info.values != "stored")


def grows_with_time(info: MetricInfo) -> bool:
    """Whether a longer time gives larger values."""
    return is_sum(info) and info.theme != "Capacity" and info.values != "stored"


def weighting_of(info: MetricInfo) -> Weighting:
    """The optimization discounts money, and the energy of each year counts the same."""
    return "objective" if info.theme == "Money" and is_sum(info) else "years"


def require_cases(
    info: MetricInfo, compared: Comparison, *keys: str | None, over_time: bool = False
) -> Comparison:
    """Leave out the sum of all periods where it means nothing, or say so."""
    for key in keys:
        if key in DIMENSIONS and not any(compared.keys(cast(Dimension, key))):
            raise ActionError(f"There are no {key}s.")
    if adds_up_over_periods(info) and not over_time:
        return compared.say_left_out()
    left = compared.without_total()
    if not left.cases:
        raise ActionError(
            "The sum of all periods has no values over time. Choose some `periods`."
            if over_time
            else f"{info.label} does not add up over the periods. Compare them instead."
        )
    return left.say_left_out()


def scale_of(info: MetricInfo) -> float:
    return 100.0 if info.unit == "%" else 1.0


def keep_largest(sizes: pd.Series, most: int) -> dict[str, str]:
    """Names in the order of their size. The smallest ones become the rest."""
    order = [str(name) for name in sizes.sort_values(ascending=False).index]
    if len(order) <= most:
        return {name: name for name in order}
    return {name: name if i < most - 1 else REST for i, name in enumerate(order)}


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
) -> Json:
    """Sum up the metric for each group.

    `regions` puts the groups into larger ones, and leaves out those that it lacks.
    """
    known = compared.known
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
    values = combined("group", "part", "side")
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
    part_of = keep_largest(parts_size, MOST_PARTS + 1)
    left_out = sum(name == REST for name in group_of.values())
    data = data.assign(group=data.group.map(group_of), part=data.part.map(part_of))
    names = sorted(dict.fromkeys(group_of.values()), key=lambda name: name == REST)
    kinds = sorted(dict.fromkeys(part_of.values()), key=lambda name: name == REST)
    sides = [side for side in ("", *SIDES) if side in set(data.side)]
    used = set(zip(data.part, data.side, strict=True))
    parts = [(part, side) for side in sides for part in kinds if (part, side) in used]

    scale = scale_of(info)
    cells = compared.subtract(combined("group", "part", "side"), fill) * scale
    totals = compared.subtract(combined("group"), fill) * scale
    painted = [] if dimension else Painter(everywhere, colors, group_by)(names)
    places = locate(known, group_by, names)
    whole = compared.subtract(combined(), fill) * scale
    totals_of = [to_json(float(whole[i].get(0, np.nan))) for i in compared.shown]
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
        "unit": units.adapt(info.unit, found.amount),
        "other_units": found.others,
        "energy_carriers": found.kinds,
        "is_sum": is_sum(info),
        "cases": compared.names(),
        "relative_to": compared.relative_to,
        "notes": [
            *compared.notes,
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
    }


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


def passes_on(rows: pd.DataFrame, marks: pd.Series) -> pd.Series:
    """Lines and transformers with both ends in the same mark of a chart.

    What they take at one end comes out at the other, so they neither supply nor
    withdraw anything there, except for what they lose.
    """
    ends = pd.DataFrame({"type": rows.type, "name": rows["name"], "mark": marks})
    return rows.type.isin(GRID) & ends.duplicated(keep=False)


def by_side(known: Rows, rows: pd.DataFrame, marks: pd.Series) -> pd.DataFrame:
    """What each row supplies, and what it withdraws as a negative number."""
    facts = cast(Facts, known)
    flows = pd.DataFrame(
        {
            "supply": facts.supply.reindex(rows.index),
            "withdrawal": -facts.withdrawal.reindex(rows.index),
        }
    )
    passing = passes_on(rows, marks)
    if passing.any():
        balance = facts.balance.reindex(rows.index)[passing]
        # Each of both ends has half of the loss.
        lost = balance.groupby([rows.type[passing], rows["name"][passing]])
        half = lost.transform("sum") / 2
        flows.loc[passing, "supply"] = half.clip(lower=0)
        flows.loc[passing, "withdrawal"] = half.clip(upper=0)
    return flows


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


def paint_case(compared: Comparison, dimension: Dimension, index: int) -> GroupKey:
    """A network, a scenario or a period as a group of a chart."""
    key = compared.cases[index].of(dimension)
    color = compared.paint(dimension, key)
    return {"key": key, "label": compared.title(dimension, key), "color": color}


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
    compared: Comparison,
    metric: Metric,
    split_by: str,
    where: Where | None,
    chosen: list[Shown] | None,
) -> tuple[list[Any], list[pd.DataFrame], Counted]:
    """The parts, the largest first, their series in each case, and what was counted.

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
        means = everything.mean().sort_values(ascending=False)
        order: list[Any] = [str(name) for name in means.index[:MOST_PARTS]]
    else:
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
    )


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
    names, cases, measured = series_of(compared, metric, split_by, where, chosen)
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
    if is_sorted:
        fewest = min(points, *map(len, lengths))
        shares = np.linspace(0, 1, fewest).tolist()
        values = side_by_side(
            [
                duration(table, hours, shares)
                for table, hours in zip(tables, lengths, strict=True)
            ]
        )
        first_of = first_of[:0]
    else:
        values = side_by_side(tables)
        if len(hours) > points:
            size = -(-len(hours) // points)
            first_of = first_of[::size]
            weights = np.add.reduceat(hours, first_of)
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
        "notes": [*compared.notes, *([] if is_sorted else differing_times(compared))],
        "positions": first_of.tolist(),
        "snapshots": [snapshot_label(n.snapshots[i]) for i in first_of.tolist()],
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


def time_unit(info: MetricInfo) -> str:
    is_power = info.over_time and info.over_time[0] in {"power", "demand", "available"}
    return "MW" if is_power else info.unit


def duration(values: np.ndarray, hours: np.ndarray, shares: list[float]) -> np.ndarray:
    """Each column from its highest to its lowest value, at these shares of the time."""
    result = np.empty((len(shares), values.shape[1]))
    for i in range(values.shape[1]):
        order = np.argsort(-values[:, i], kind="stable")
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
    names, (found,), measured = series_of(compared, metric, split_by, where, chosen)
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
