"""Sum up a solved network by carrier, with PyPSA's own statistics."""

import re
from typing import TypedDict, cast

import numpy as np
import pandas as pd
import pypsa

from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import ActionError, Amount, Json, components, to_json
from pypsa_gui.features.results import carriers
from pypsa_gui.features.results.tables import Head, output, time_mean

GRID = ("Line", "Transformer")
MOST_SERIES = 9
"""More areas than this are hard to tell apart, so the smallest ones are summed up."""


class CarrierRow(TypedDict):
    type: ComponentType
    carrier: str
    label: str
    color: str
    capacity: Amount
    capacity_unit: str | None
    capacity_added: Amount
    supplied: Amount
    withdrawn: Amount
    capacity_factor: Amount
    curtailed: Amount
    """Only for carriers whose availability changes over time, like wind."""
    capital_cost: Amount
    operating_cost: Amount
    market_value: Amount


class Price(TypedDict):
    bus_carrier: str
    price: Amount


class Statistics(Head):
    total_cost: Amount
    """Unlike the objective, it includes the capital cost of existing capacity."""
    prices: list[Price]
    """Means over time and all buses of a kind. None if a run has whole units."""
    carriers: list[CarrierRow]


class Area(TypedDict):
    type: ComponentType | None
    carrier: str
    label: str
    color: str
    values: list[Amount]
    mean: Amount


class Dispatch(Head):
    bus: str | None
    bus_carrier: str
    bus_carriers: list[str]
    start: int
    positions: list[int]
    """The number of the first snapshot that each value stands for."""
    snapshots: list[str]
    supply: list[Area]
    """Negative values are withdrawals, for example while a battery charges."""
    demand: list[Amount]
    mean_demand: Amount
    price: list[Amount]
    """None if the run has whole units, because it has no prices then."""
    mean_price: Amount


class BranchState(TypedDict):
    type: ComponentType
    name: str
    power: Amount
    """Positive from bus0 to bus1."""
    loading: Amount


class BusState(TypedDict):
    name: str
    price: Amount


class SnapshotState(Head):
    index: int
    snapshot: str
    branches: list[BranchState]
    buses: list[BusState]


def add_zeros(n: pypsa.Network) -> None:
    """Give PyPSA the series back that are zero throughout, see `output`."""
    for type_, info in CATALOGUE.items():
        c = components(n, type_)
        ports = [attr for attr in c.dynamic if re.fullmatch(r"p\d*", attr)]
        for attr in {*info.result_series, *ports}:
            c.dynamic[attr] = output(n, type_, attr)


def statistics(n: pypsa.Network, colors: pypsa.Network) -> Json:
    add_zeros(n)
    prices = time_mean(n, output(n, "Bus", "marginal_price"))
    by_carrier = {"nice_names": False, "drop_zero": False}
    s = n.statistics
    columns = {
        "capacity": s.optimal_capacity(**by_carrier),
        "capacity_added": s.expanded_capacity(**by_carrier),
        "supplied": s.supply(groupby="carrier", **by_carrier),
        "withdrawn": s.withdrawal(groupby="carrier", **by_carrier),
        "capacity_factor": s.capacity_factor(**by_carrier),
        "curtailed": s.curtailment(**by_carrier),
        "capital_cost": s.capex(**by_carrier),
        "operating_cost": s.opex(**by_carrier),
        "market_value": s.market_value(**by_carrier),
    }
    table = pd.DataFrame({k: v for k, v in columns.items() if len(v)})
    table = table.reindex(columns=list(columns))
    rows: list[Json] = []
    for key, row in table.iterrows():
        type_, carrier = cast(tuple[str, str], key)
        if type_ not in CATALOGUE:
            continue
        values = {str(k): to_json(v) for k, v in row.items()}
        capacity = CATALOGUE[type_].capacity
        unit = components(n, type_).defaults.unit[capacity] if capacity else None
        if capacity is None:
            values["capacity"] = values["capacity_added"] = None
        if not varies(n, type_, carrier):
            values["curtailed"] = None
        if type_ != "Generator" or prices.isna().all():
            values["market_value"] = None
        rows.append(
            {
                "type": type_,
                "carrier": carrier,
                "label": carriers.label(n, type_, carrier),
                "color": carriers.color(colors, carrier),
                "capacity_unit": unit,
                **values,
            }
        )
    rows.sort(key=lambda row: (row["type"] in GRID, -(row["supplied"] or 0)))
    return {
        "total_cost": to_json(
            float(table[["capital_cost", "operating_cost"]].sum().sum())
        ),
        "prices": [
            {"bus_carrier": str(carrier), "price": to_json(price)}
            for carrier, price in prices.groupby(n.buses.carrier, sort=False)
            .mean()
            .items()
        ],
        "carriers": rows,
    }


def varies(n: pypsa.Network, type_: ComponentType, carrier: str) -> bool:
    c = components(n, type_)
    if "p_max_pu" not in c.dynamic or "carrier" not in c.static:
        return False
    members = c.static.index[c.static.carrier == carrier]
    return bool(members.isin(c.dynamic["p_max_pu"].columns).any())


def dispatch(
    n: pypsa.Network,
    colors: pypsa.Network,
    bus: str | None,
    bus_carrier: str | None,
    start: int,
    count: int | None,
    points: int,
) -> Json:
    if bus is not None and bus not in n.buses.index:
        raise ActionError(f"Bus '{bus}' is not part of these results.")
    if start >= len(n.snapshots):
        raise ActionError(f"There are only {len(n.snapshots)} snapshots.")
    levels = ["bus", "carrier"] if bus else ["bus_carrier", "carrier"]
    balance = n.statistics.energy_balance(
        groupby=levels, groupby_time=False, nice_names=False
    ).fillna(0.0)

    known = list(dict.fromkeys(n.buses.carrier))
    if bus is not None:
        bus_carrier = str(n.buses.at[bus, "carrier"])
        # What the bus does not produce itself comes over lines and transformers.
        balance = at_level(balance, "bus", bus)
    else:
        demand = balance[balance.index.get_level_values("component") == "Load"]
        by_demand = demand.sum(axis=1).groupby(level="bus_carrier").sum()
        if bus_carrier is None:
            bus_carrier = str(by_demand.idxmin()) if len(by_demand) else known[0]
        if bus_carrier not in known:
            raise ActionError(f"There is no bus with the carrier '{bus_carrier}'.")
        balance = at_level(balance, "bus_carrier", bus_carrier)

    is_load = balance.index.get_level_values("component") == "Load"
    is_grid = balance.index.get_level_values("component").isin(GRID)
    demand = -balance[is_load].sum()
    supply = balance[~is_load & ~is_grid]
    supply = supply[supply.abs().sum(axis=1) > 1e-3]
    buses = [bus] if bus else n.buses.index[n.buses.carrier == bus_carrier]
    prices = output(n, "Bus", "marginal_price")[buses].mean(axis=1)

    window = slice(start, None if count is None else start + count)
    weights = n.snapshot_weightings.objective.iloc[window]
    total = weights.sum()
    size = max(1, -(-len(weights) // points))
    bins = np.arange(len(weights)) // size

    def mean(series: pd.Series) -> Amount:
        return to_json(float((series.iloc[window] * weights).sum(skipna=False) / total))

    def values(series: pd.Series) -> list[Amount]:
        """Mean of the snapshots that share a point."""
        part = series.iloc[window]
        if size > 1:
            # A sum over a group would turn unknown prices into zeros.
            part = (part * weights).groupby(bins).sum(min_count=1)
            part = part / weights.groupby(bins).sum()
        return [to_json(float(v)) for v in part]

    main = largest(supply)
    areas: list[Json] = [
        {
            "type": type_,
            "carrier": carrier,
            "label": carriers.label(n, type_, carrier),
            "color": carriers.color(colors, carrier),
            "values": values(row),
            "mean": mean(row),
        }
        for (type_, carrier), row in main.items()
    ]
    if len(supply) > len(main):
        rest = supply.drop(index=list(main)).sum()
        areas.append(extra("Other", carriers.OTHER, values(rest), mean(rest)))
    if bus is not None:
        traded = demand - supply.sum()
        areas.append(extra("Net import", "#d8cbbb", values(traded), mean(traded)))
    first = np.arange(len(weights))[::size] + start
    return {
        "bus": bus,
        "bus_carrier": bus_carrier,
        "bus_carriers": known,
        "start": start,
        "positions": first.tolist(),
        "snapshots": [str(to_json(n.snapshots[i])) for i in first],
        "supply": areas,
        "demand": values(demand),
        "mean_demand": mean(demand),
        "price": values(prices),
        "mean_price": mean(prices),
    }


def at_level(balance: pd.DataFrame, level: str, value: str) -> pd.DataFrame:
    return balance[balance.index.get_level_values(level) == value].droplevel(level)


def largest(supply: pd.DataFrame) -> dict[tuple[str, str], pd.Series]:
    order = supply.abs().sum(axis=1).sort_values(ascending=False).index
    keep = order if len(order) <= MOST_SERIES else order[: MOST_SERIES - 1]
    return {key: supply.loc[key] for key in keep}


def extra(label: str, color: str, values: list[Amount], mean: Amount) -> Json:
    return {
        "type": None,
        "carrier": "",
        "label": label,
        "color": color,
        "values": values,
        "mean": mean,
    }


def snapshot_state(n: pypsa.Network, index: int, limit: int) -> Json:
    if index >= len(n.snapshots):
        raise ActionError(f"There are only {len(n.snapshots)} snapshots.")
    branches: list[Json] = []
    for type_, info in CATALOGUE.items():
        if info.measure is None or info.measure[0] != "loading":
            continue
        c = components(n, type_)
        if c.static.empty:
            continue
        # The power at bus0 tells the direction, also if a process runs in reverse.
        power = output(n, type_, "p0").iloc[index]
        used = output(n, type_, info.measure[1]).iloc[index]
        capacity = c.static[f"{info.capacity}_opt"]
        loading = used.abs() / capacity.where(capacity > 0)
        branches += [
            {
                "type": type_,
                "name": name,
                "power": to_json(p),
                "loading": to_json(share),
            }
            for name, p, share in zip(power.index, power, loading, strict=True)
        ]
    branches.sort(key=lambda b: -(b["loading"] or 0))
    prices = output(n, "Bus", "marginal_price").iloc[index].sort_values(ascending=False)
    return {
        "index": index,
        "snapshot": str(to_json(n.snapshots[index])),
        "branches": branches[:limit],
        "buses": [
            {"name": name, "price": to_json(price)}
            for name, price in prices.head(limit).items()
        ],
    }
