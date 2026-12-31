"""The statistics that charts can show, and how each of them adds up."""

from dataclasses import dataclass
from typing import Literal

from gridduet.features.results.cases import Weighting
from gridduet.features.results.facts import GRID, Direction, Quantity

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
    "grid_size",
    "grid_added",
    "total_cost",
    "capital_cost",
    "fixed_cost",
    "operating_cost",
    "revenue",
    "market_value",
    "price",
    "limit_price",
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
    "curtailment": MetricInfo(
        "Curtailment",
        "Energy",
        "MWh",
        "curtailment",
        over_time=("curtailment", "both"),
    ),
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
    "grid_size": MetricInfo(
        "Grid size",
        "Capacity",
        "MW km",
        "grid_size",
        types=("Line", "Link"),
        note="capacity times length",
    ),
    "grid_added": MetricInfo(
        "Added grid",
        "Capacity",
        "MW km",
        "grid_added",
        types=("Line", "Link"),
        note="added capacity times length",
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
        # A bus has the carrier of its energy, and no technology.
        group_by="bus_carrier",
    ),
    "limit_price": MetricInfo(
        "Price of limits",
        "Money",
        "per MWh",
        "limit_price",
        types=("GlobalConstraint",),
        is_mean=True,
        group_by="name",
        note="what one unit less would cost, such as the CO2 price",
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
LIMIT_PRICE = "limit_price"
"""The only one of the limits, which are at no bus."""
INPUT_METRICS = [key for key, info in METRICS.items() if info.source == "inputs"]
CROSSING = {"balance", "supply", "withdrawal", "revenue", "price"}
"""Of a composite, these are only what it exchanges with the rest of the network."""

BY_COMPOSITE = {
    *("energy_balance", "net_balance", "supply", "withdrawal", "revenue"),
    *("total_cost", "capital_cost", "fixed_cost", "operating_cost", "installed_cost"),
}
"""The metrics of a composite as a whole. The capacities of its parts do not add up."""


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


def scale_of(info: MetricInfo) -> float:
    return 100.0 if info.unit == "%" else 1.0


def time_unit(info: MetricInfo) -> str:
    powers = {"power", "demand", "available", "curtailment"}
    is_power = info.over_time and info.over_time[0] in powers
    return "MW" if is_power else info.unit
