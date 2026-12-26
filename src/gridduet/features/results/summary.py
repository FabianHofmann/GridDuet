"""Sum up the inputs in a few numbers and by technology, before any run."""

from collections.abc import Sequence
from typing import TypedDict, cast

import pandas as pd
import pypsa

from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import Amount, Json, components, to_json
from gridduet.core.refs import Shown
from gridduet.features.results import carriers, units
from gridduet.features.results.facts import GRID, component_of, covered
from gridduet.features.results.inputs import InputFacts
from gridduet.features.results.tables import hours_of

ORDER = ("Generator", "StorageUnit", "Store", "Link", "Process", "Load")
"""Which types come first in the table. The grid is at its end."""


class TypeCount(TypedDict):
    type: ComponentType
    count: int


class Size(TypedDict):
    unit: str
    amount: Amount


class Demand(TypedDict):
    unit: str
    amount: Amount
    peak: Amount
    """The highest demand of all loads together, at one snapshot."""
    peak_unit: str


class InputRow(TypedDict):
    type: ComponentType
    carrier: str
    label: str
    color: str
    count: int
    """Also those that the numbers leave out, such as what is not active."""
    capacity: Amount
    """Without unlimited capacities, such as load shedding."""
    expansion_limit: Amount
    """The sum for those that can expand. None if none can."""
    capacity_unit: str | None
    availability: Amount
    """The mean share, only for what is not always available, such as wind."""
    marginal_cost: Amount
    investment_cost: Amount
    """For one more unit of capacity, only for what can expand."""
    unit: str
    """What the marginal cost is for, such as MWh or t."""


class InputSummary(TypedDict):
    counts: list[TypeCount]
    generation: list[Size]
    """The installed capacity of the generators. Tonnes cannot be added to MWh."""
    storage: list[Size]
    demand: list[Demand]
    snapshots: int
    hours: Amount
    """How long they are, as some can stand for more hours than one."""
    technologies: list[InputRow]


def chosen_rows(rows: pd.DataFrame, chosen: Sequence[Shown] | None) -> pd.DataFrame:
    """The components of a selection, each with all of its buses.

    A composite is all of its parts here, with the buses inside of it.
    """
    if chosen is None:
        return rows
    composites = [ref.name for ref in chosen if ref.type == "Composite"]
    others = [ref for ref in chosen if ref.type != "Composite"]
    found = covered(rows, others, whole=True) | rows.composite.isin(composites)
    return rows[component_of(rows).isin(component_of(rows[found]))]


def summary(
    known: InputFacts, colors: pypsa.Network, chosen: Sequence[Shown] | None
) -> Json:
    n = known.n
    rows = chosen_rows(known.rows, chosen)
    # What a component has only once is in the unit of its first bus.
    once = rows[rows.port.isin(("", "0"))]
    sizes = pd.DataFrame(
        {
            "capacity": known.installed.combine_first(known.installed_storage),
            "storage": known.installed_storage,
            "expansion_limit": known.expansion_limit,
            "demand": withdrawn(known),
            "availability": known.availability,
            "marginal_cost": known.marginal_cost,
            "investment_cost": known.investment_cost,
        }
    ).reindex(once.index)
    counts = once.type.value_counts()

    def by_unit(values: pd.Series) -> dict[str, float]:
        """One sum for each unit, with the largest first."""
        values = values.dropna()
        sums = values.groupby(once.unit[values.index]).sum()
        return dict(sums[sums != 0].sort_values(ascending=False, key=abs))

    demand = [
        {
            "unit": unit,
            "amount": to_json(amount),
            "peak": to_json(peak(known, once[once.type == "Load"], unit)),
            "peak_unit": units.rate(unit),
        }
        for unit, amount in by_unit(sizes.demand).items()
    ]
    technologies = [
        technology(n, colors, *cast(tuple[ComponentType, str], key), at, sizes)
        for key, at in once[once.type != "Bus"].groupby(
            ["type", once.carrier.fillna("")], sort=False
        )
    ]
    place = {type_: i for i, type_ in enumerate(ORDER)}
    technologies.sort(
        key=lambda row: (
            row["type"] in GRID,
            place.get(row["type"], len(place)),
            -(row["capacity"] or 0),
        )
    )
    return {
        "counts": [
            {"type": type_, "count": int(counts[type_])}
            for type_ in CATALOGUE
            if type_ in counts
        ],
        "generation": [
            {"unit": units.rate(unit), "amount": to_json(amount)}
            for unit, amount in by_unit(
                sizes.capacity[once.type == "Generator"]
            ).items()
        ],
        "storage": [
            {"unit": unit, "amount": to_json(amount)}
            for unit, amount in by_unit(sizes.storage).items()
        ],
        "demand": demand,
        "snapshots": len(n.snapshots),
        "hours": to_json(float(hours_of(n).sum())),
        "technologies": technologies,
    }


def loads_over_time(known: InputFacts) -> pd.DataFrame:
    """What each load takes. Those that only give, such as emissions, are no demand."""
    return known.series("demand")["Load"].clip(lower=0)


def withdrawn(known: InputFacts) -> pd.Series:
    demand = hours_of(known.n).to_numpy(float) @ loads_over_time(known)
    index = pd.MultiIndex.from_product([["Load"], demand.index, [""]])
    return pd.Series(demand.to_numpy(float), index=index)


def peak(known: InputFacts, loads: pd.DataFrame, unit: str) -> float:
    series = loads_over_time(known)
    names = series.columns.intersection(pd.Index(loads["name"][loads.unit == unit]))
    return float(series[names].sum(axis=1).max())


def technology(
    n: pypsa.Network,
    colors: pypsa.Network,
    type_: ComponentType,
    carrier: str,
    at: pd.DataFrame,
    sizes: pd.DataFrame,
) -> Json:
    amount = units.common(at.unit)
    # What has another unit counts as a component, but cannot be added.
    values = sizes.loc[at.index[at.unit == amount]]
    size = CATALOGUE[type_].capacity
    unit = components(n, type_).defaults.unit[size] if size else None
    return {
        "type": type_,
        "carrier": carrier,
        "label": carriers.label(n, type_, carrier),
        "color": carriers.color(colors, carrier),
        "count": len(at),
        "capacity": to_json(values.capacity.sum(min_count=1)),
        "expansion_limit": to_json(values.expansion_limit.sum(min_count=1)),
        "capacity_unit": None if unit is None else units.adapt(str(unit), amount),
        "availability": to_json(values.availability.mean()),
        "marginal_cost": to_json(values.marginal_cost.mean()),
        "investment_cost": to_json(values.investment_cost.mean()),
        "unit": amount,
    }
