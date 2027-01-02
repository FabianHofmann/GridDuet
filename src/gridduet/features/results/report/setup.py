"""Sum up the inputs of a network, for the start of a report."""

from typing import TypedDict

import numpy as np
import pandas as pd
import pypsa

from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import Amount, components, to_json
from gridduet.core.recipe import DataSource
from gridduet.core.session import Snapshots, snapshots
from gridduet.features.results import carriers, units
from gridduet.features.results.facts import active
from gridduet.features.results.inputs import input_facts
from gridduet.features.results.tables import hours_of

SHOWN = ("Generator", "StorageUnit", "Store", "Link", "Process", "Line", "Transformer")


class SetupRow(TypedDict):
    type: ComponentType
    carrier: str
    label: str
    color: str
    count: int
    capacity: Amount
    """What is there before the optimization. None if they count different things."""
    unit: str
    expandable: int
    """How many of them the optimization can build or make larger."""
    marginal_cost: Amount
    """The mean, or None where it is always 0."""
    capital_cost: Amount
    """The mean of those that can expand."""


class SetupDemand(TypedDict):
    bus_carrier: str
    energy: Amount
    unit: str


class SetupLimit(TypedDict):
    name: str
    text: str


class SetupSummary(TypedDict):
    snapshots: Snapshots
    hours: Amount
    """How many hours all snapshots stand for."""
    counts: dict[ComponentType, int]
    demand: list[SetupDemand]
    technologies: list[SetupRow]
    limits: list[SetupLimit]
    sources: list[DataSource]
    """The published data that has filled the network, to cite it."""


def summarize(
    n: pypsa.Network, state_id: int, colors: pypsa.Network, sources: list[DataSource]
) -> SetupSummary:
    found: list[SetupRow] = []
    for type_ in SHOWN:
        found += technologies(n, type_, colors)
    return {
        "snapshots": snapshots(n),
        "hours": to_json(float(hours_of(n).sum())),
        "counts": {t: count for t in CATALOGUE if (count := len(existing(n, t)))},
        "demand": demand(n, state_id),
        "technologies": found,
        "limits": limits(n),
        "sources": sources,
    }


def existing(n: pypsa.Network, type_: ComponentType) -> pd.Index:
    """Those that the optimization uses."""
    c = components(n, type_)
    return active(c) if "active" in c.static else c.static.index


def technologies(
    n: pypsa.Network, type_: ComponentType, colors: pypsa.Network
) -> list[SetupRow]:
    c = components(n, type_)
    static = c.static.loc[existing(n, type_)]
    if static.empty:
        return []
    size = str(CATALOGUE[type_].capacity)
    bus = static["bus" if "bus" in static else "bus0"]
    counted = units.of_buses(n, bus)
    rows: list[SetupRow] = []
    keys = static["carrier"].fillna("").astype(str)
    for carrier, part in static.groupby(keys, sort=False):
        unit = counted[part.index].unique()
        rate = unit[0] if type_ == "Store" else units.rate(str(unit[0]))
        # What can expand from nothing has a capacity of 0 until then.
        capacity = float(part[size].sum()) if len(unit) == 1 else None
        grows = part[f"{size}_extendable"].astype(bool)
        costs = running_costs(n, type_, part.index)
        # As PyPSA counts it: with an annuity if there is a lifetime.
        invest = c.capital_cost[part.index[grows]]
        rows.append(
            {
                "type": type_,
                "carrier": str(carrier),
                "label": carriers.label(n, type_, str(carrier)),
                "color": carriers.color(colors, str(carrier)),
                "count": len(part),
                "capacity": None if capacity is None else to_json(capacity),
                "unit": str(rate) if len(unit) == 1 else "",
                "expandable": int(grows.sum()),
                "marginal_cost": to_json(costs),
                "capital_cost": to_json(float(invest.mean())) if len(invest) else None,
            }
        )
    return sorted(rows, key=lambda row: row["label"])


def running_costs(
    n: pypsa.Network, type_: ComponentType, names: pd.Index
) -> float | None:
    """The mean over time and the components. Some snapshots stand for more hours."""
    c = components(n, type_)
    if "marginal_cost" not in c.static:
        return None
    costs = c.static.loc[names, "marginal_cost"].astype(float)
    varying = c.dynamic["marginal_cost"]
    varying = varying.loc[:, varying.columns.isin(names)]
    if not costs.any() and not varying.to_numpy().any():
        return None
    hours = hours_of(n, True).to_numpy(float)
    if len(varying.columns) and hours.sum() > 0:
        costs[varying.columns] = hours @ varying.to_numpy(float) / hours.sum()
    return float(np.nan_to_num(costs.mean()))


def demand(n: pypsa.Network, state_id: int) -> list[SetupDemand]:
    energy = input_facts(n, state_id).demand
    loads = components(n, "Load").static
    if loads.empty:
        return []
    names = energy.index.get_level_values(1)
    buses = loads.bus.reindex(names)
    kinds = n.buses.carrier.reindex(buses).fillna("").to_numpy()
    counted = units.of_buses(n, buses).to_numpy()
    rows = pd.DataFrame({"kind": kinds, "unit": counted, "energy": energy.to_numpy()})
    sums = rows.groupby(["kind", "unit"], as_index=False).energy.sum()
    return [
        {"bus_carrier": str(kind), "energy": to_json(float(value)), "unit": str(unit)}
        for kind, unit, value in zip(sums.kind, sums.unit, sums.energy, strict=True)
        if value
    ]


def limits(n: pypsa.Network) -> list[SetupLimit]:
    static = components(n, "GlobalConstraint").static
    found: list[SetupLimit] = []
    for name, row in static.iterrows():
        sense = {"<=": "at most", ">=": "at least", "==": "exactly"}.get(
            str(row.sense), str(row.sense)
        )
        about = str(row.carrier_attribute).replace("_", " ")
        kind = str(row.type).replace("_", " ")
        text = f"{kind} of {about}: {sense} {row.constant:,.10g}"
        if row.bus:
            text += f" at {row.bus}"
        if pd.notna(row.investment_period):
            text += f" in {row.investment_period:.0f}"
        found.append({"name": str(name), "text": text})
    return found
