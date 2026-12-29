"""Sum up a solved network by carrier, with PyPSA's own statistics."""

from collections.abc import Sequence
from typing import Any, Literal, TypedDict, cast

import numpy as np
import pandas as pd
import pypsa

from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import (
    ActionError,
    Amount,
    Json,
    components,
    names,
    snapshot_label,
    to_json,
)
from gridduet.core.groups import instances
from gridduet.core.refs import Shown
from gridduet.features.results import carriers, units
from gridduet.features.results.facts import GRID, component_of, covered, facts
from gridduet.features.results.tables import Exchange, Head, hours_of, output

SEPARATOR = "\n"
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
    unit: str
    """What is supplied and withdrawn. Of several units, the one of most buses."""
    other_units: list[str]
    """What else is supplied or withdrawn, and not in the numbers."""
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
    unit: str
    """What the price is for, such as MWh or t."""
    price: Amount


class Missing(TypedDict):
    type: ComponentType | Literal["Composite"]
    name: str


class Demanded(TypedDict):
    unit: str
    amount: Amount
    """What loads take, without those that only give, such as emissions."""


class PreviousNumbers(TypedDict):
    """The main numbers of the run before, of the same components, scenario, period
    and hours."""

    solved_at: str | None
    total_cost: Amount
    objective: Amount
    prices: list[Price]
    demand: list[Demanded]
    kept_as: int | None
    """The open network that has these results, see `previous_run` of
    duplicate_network."""


class Statistics(Head):
    total_cost: Amount
    """Unlike the objective, it includes the capital cost of existing capacity."""
    prices: list[Price]
    """Means over time and all buses of a kind. None if a run has whole units. Those
    where most money changes hands come first."""
    carriers: list[CarrierRow]
    demand: list[Demanded]
    hours: Amount
    """How many hours the energy is for. Costs can have other weights, and include
    capital costs, which are usually those of a year."""
    missing: list[Missing]
    """The chosen components that these results do not know."""
    previous: PreviousNumbers | None
    """None without a run before with other results, or if it cannot be compared."""


class Area(TypedDict):
    type: ComponentType | None
    carrier: str
    label: str
    color: str
    values: list[Amount]
    mean: Amount


class Dispatch(Head):
    bus_carrier: str
    bus_carriers: list[str]
    """The kinds of bus to choose from. None if the chosen components have neither
    supply nor demand, such as lines."""
    unit: str
    """Of all but the price, such as MW or t/h."""
    price_unit: str
    other_units: list[str]
    """What is counted in these is left out, because it cannot be added."""
    start: int
    positions: list[int]
    """The number of the first snapshot that each value stands for."""
    snapshots: list[str]
    mean_of: int
    """How many snapshots each value is the mean of."""
    hours_each: Amount
    """How many hours those are, or None if not all values have as many."""
    supply: list[Area]
    """Negative values are withdrawals, for example while a battery charges."""
    demand: list[Amount]
    mean_demand: Amount
    price: list[Amount]
    """None if the run has whole units, because it has no prices then."""
    mean_price: Amount
    missing: list[Missing]
    """The chosen components that these results do not know."""


class BranchState(TypedDict):
    type: ComponentType
    name: str
    unit: str
    """Of the power, such as MW or t/h."""
    power: Amount
    """Positive from bus0 to bus1."""
    loading: Amount


class BusState(TypedDict):
    name: str
    unit: str
    """What the price is for, such as MWh or t."""
    price: Amount


class SnapshotState(Head):
    index: int
    snapshot: str
    branches: list[BranchState]
    buses: list[BusState]
    exchanges: list[Exchange]
    """The power of each composite."""


def missing(n: pypsa.Network, chosen: Sequence[Shown] | None) -> list[Missing]:
    refs = chosen or []
    known = instances(n) if any(ref.type == "Composite" for ref in refs) else {}
    return [
        {"type": ref.type, "name": ref.name}
        for ref in refs
        if ref.name not in (known if ref.type == "Composite" else names(n, ref.type))
    ]


def statistics(
    n: pypsa.Network, colors: pypsa.Network, chosen: Sequence[Shown] | None
) -> Json:
    known = facts(n)
    rows = known.rows
    at = rows if chosen is None else rows[covered(rows, chosen)]
    # What a component has only once, such as its cost, counts wherever it is chosen.
    parts = at if chosen is None else rows[covered(rows, chosen, whole=True)]
    whole = rows[component_of(rows).isin(component_of(parts))]

    def total(values: pd.Series, among: pd.DataFrame = whole) -> pd.Series:
        keys = [among.type.to_numpy(), among.carrier.fillna("").to_numpy()]
        return values.reindex(among.index).groupby(keys).sum(min_count=1)

    # A link can take energy and give tonnes, which cannot be one number.
    kinds_at = pd.Series(
        list(zip(at.type, at.carrier.fillna(""), strict=True)), index=at.index
    )
    amounts = {key: units.common(found) for key, found in at.unit.groupby(kinds_at)}
    fits = at[(at.unit == kinds_at.map(amounts)).to_numpy(bool)]
    others = {
        key: sorted(set(found) - {amounts[key]})
        for key, found in at.unit.groupby(kinds_at)
    }
    # What a component has only once is in the unit of its first bus.
    first = whole[whole.port.isin(("", "0"))]
    kinds_of = pd.Series(
        list(zip(first.type, first.carrier.fillna(""), strict=True)), index=first.index
    )
    sized = {key: units.common(found) for key, found in first.unit.groupby(kinds_of)}
    once = first[(first.unit == kinds_of.map(sized)).to_numpy(bool)]

    capacity = total(known.capacity, once)
    table = pd.DataFrame(
        {
            "capacity": capacity,
            "capacity_added": total(known.capacity_added, once),
            "supplied": total(known.supply, fits),
            "withdrawn": total(known.withdrawal, fits),
            "capacity_factor": total(known.operation, once) / capacity,
            "curtailed": total(known.curtailment, once),
            "capital_cost": total(known.capital_cost),
            "operating_cost": total(known.operating_cost),
            "market_value": total(known.revenue, once)
            / total(known.operated_energy, once),
        }
    ).dropna(how="all")
    has_prices = known.has_prices
    found: list[Json] = []
    for key, row in table.iterrows():
        type_, carrier = cast(tuple[str, str], key)
        values = {str(k): to_json(v) for k, v in row.items()}
        size = CATALOGUE[type_].capacity
        unit = components(n, type_).defaults.unit[size] if size else None
        if unit is not None:
            unit = units.adapt(str(unit), sized.get(key, units.ENERGY))
        if type_ != "Generator" or not has_prices:
            values["market_value"] = None
        found.append(
            {
                "type": type_,
                "carrier": carrier,
                "label": carriers.label(n, type_, carrier),
                "color": carriers.color(colors, carrier),
                "capacity_unit": unit,
                "unit": amounts.get(key, units.ENERGY),
                "other_units": others.get(key, []),
                **values,
            }
        )
    found.sort(key=lambda row: (row["type"] in GRID, -(row["supplied"] or 0)))
    is_priced = (rows.type == "Bus") & rows.bus.isin(at.bus)
    kinds = rows.bus_carrier[is_priced]
    priced = {
        kind: units.preferred(u) for kind, u in rows.unit[is_priced].groupby(kinds)
    }
    is_same = rows.unit[is_priced] == kinds.map(priced)
    prices, kinds = known.price[is_priced][is_same], kinds[is_same]
    # Money compares MWh with tonnes. Without prices, only the amounts are left.
    traded = (known.revenue if has_prices else known.balance).reindex(at.index).abs()
    ranks = traded.groupby(at.bus_carrier).sum()
    means = prices.groupby(kinds, sort=False).mean()
    order = ranks.reindex(means.index, fill_value=0).sort_values(
        ascending=False, kind="stable"
    )
    return {
        "total_cost": to_json(float(known.total_cost.reindex(whole.index).sum())),
        "prices": [
            {
                "bus_carrier": str(carrier),
                "unit": priced[carrier],
                "price": to_json(price),
            }
            for carrier, price in means[order.index].items()
        ],
        "carriers": found,
        "demand": demanded(found),
        "hours": to_json(float(hours_of(n).sum())),
        "missing": missing(n, chosen),
    }


def demanded(rows: list[Json]) -> list[Json]:
    amounts: dict[str, float] = {}
    for row in rows:
        if row["type"] == "Load":
            more = row["withdrawn"] or 0.0
            amounts[row["unit"]] = amounts.get(row["unit"], 0.0) + more
    return [
        {"unit": unit, "amount": to_json(amount)}
        for unit, amount in amounts.items()
        if amount != 0 or len(amounts) == 1
    ]


def ranks(networks: Sequence[pypsa.Network]) -> dict[tuple[str, str], float]:
    """How much each technology supplies at most in any of these networks."""
    found: dict[tuple[str, str], float] = {}
    for n in networks:
        known = facts(n)
        rows = known.rows[~known.rows.type.isin((*GRID, "Bus", "Load"))]
        amounts = known.balance.reindex(rows.index).abs()
        keys = [rows.type.to_numpy(), rows.carrier.fillna("").to_numpy()]
        for key, amount in (amounts.groupby(keys).sum() / hours_of(n).sum()).items():
            type_, carrier = cast(tuple[str, str], key)
            found[type_, carrier] = max(found.get((type_, carrier), 0.0), float(amount))
    return found


def dispatch(
    n: pypsa.Network,
    colors: pypsa.Network,
    chosen: Sequence[Shown] | None,
    bus_carrier: str | None,
    start: int,
    count: int | None,
    points: int,
    order: dict[tuple[str, str], float] | None = None,
) -> Json:
    """`order` is that of the technologies, so that all networks have the same."""
    if start >= len(n.snapshots):
        raise ActionError(f"There are only {len(n.snapshots)} snapshots.")
    known = facts(n)
    # Lines and transformers only pass on what others supply. But as the connection of a
    # composite, they bring what the composite supplies.
    rows = known.rows
    composites = [ref.name for ref in chosen or [] if ref.type == "Composite"]
    connects = rows.crosses & rows.composite.isin(composites)
    rows = rows[~rows.type.isin(GRID) | connects]
    if chosen is not None:
        rows = rows[covered(rows, chosen)]
    kinds = [k for k in dict.fromkeys(n.buses.carrier) if k in set(rows.bus_carrier)]
    if bus_carrier is not None and bus_carrier not in set(n.buses.carrier):
        raise ActionError(f"There is no bus with the carrier '{bus_carrier}'.")
    if bus_carrier not in kinds:
        bus_carrier = main_kind(n, rows)
    rows = rows[rows.bus_carrier == bus_carrier]
    amount = units.preferred(rows.unit)
    other_units = sorted(set(rows.unit) - {amount})
    rows = rows[rows.unit == amount]
    buses = rows.bus.unique()
    # What some buses do not supply themselves comes over lines and transformers.
    places = [ref.name for ref in chosen or [] if ref.type == "Bus"]
    is_place = bool(places) and bool(rows.bus.isin(places).all())
    rows = rows[rows.type != "Bus"]

    series = rows.type + SEPARATOR + rows.carrier.fillna("")
    balance = known.over_time("power", series).T
    keys = [tuple(str(name).split(SEPARATOR)) for name in balance.index]
    balance.index = pd.MultiIndex.from_tuples(keys, names=["component", "carrier"])
    is_load = balance.index.get_level_values("component") == "Load"
    demand = -balance[is_load].sum()
    supply = balance[~is_load]
    supply = supply[supply.abs().sum(axis=1) > 1e-3]
    prices = output(n, "Bus", "marginal_price")[buses].mean(axis=1)

    window = slice(start, None if count is None else start + count)
    weights = hours_of(n).iloc[window]
    size = max(1, -(-len(weights) // points))
    bins = np.arange(len(weights)) // size

    price_weights = hours_of(n, is_price=True).iloc[window]

    def mean(series: pd.Series, weights: pd.Series = weights) -> Amount:
        total = (series.iloc[window] * weights).sum(skipna=False)
        return to_json(float(total / weights.sum()))

    def values(series: pd.Series, weights: pd.Series = weights) -> list[Amount]:
        """Mean of the snapshots that share a point."""
        part = series.iloc[window]
        if size > 1:
            # A sum over a group would turn unknown prices into zeros.
            part = (part * weights).groupby(bins).sum(min_count=1)
            part = part / weights.groupby(bins).sum()
        return [to_json(float(v)) for v in part]

    main = largest(supply)
    if order:
        main = dict(sorted(main.items(), key=lambda x: -order.get(x[0], 0.0)))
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
    traded = demand - supply.sum()
    if is_place and traded.abs().max() > 1e-3:
        areas.append(extra("Net import", "#d8cbbb", values(traded), mean(traded)))
    first = np.arange(len(weights))[::size] + start
    lengths = weights.groupby(bins).sum().to_numpy()
    # The last value can stand for fewer snapshots.
    is_even = len(lengths) < 3 or np.allclose(lengths[:-1], lengths[0])
    return {
        "bus_carrier": bus_carrier,
        "bus_carriers": kinds,
        "unit": units.rate(amount),
        "price_unit": f"per {amount}",
        "other_units": other_units,
        "start": start,
        "positions": first.tolist(),
        "snapshots": [snapshot_label(n.snapshots[i]) for i in first],
        "mean_of": size,
        "hours_each": float(lengths[0]) if size > 1 and is_even else None,
        "supply": areas,
        "demand": values(demand),
        "mean_demand": mean(demand),
        "price": values(prices, price_weights),
        "mean_price": mean(prices, price_weights),
        "missing": missing(n, chosen),
    }


def main_kind(n: pypsa.Network, among: pd.DataFrame | None = None) -> str:
    """The kind of bus with the highest demand, of all rows or of some."""
    known = facts(n)
    rows = known.rows if among is None else among
    loads = rows[rows.type == "Load"]
    if len(loads):
        demand = known.balance.reindex(loads.index).groupby(loads.bus_carrier).sum()
        return str(demand.idxmin())
    if among is None:
        return str(n.buses.carrier.iloc[0])
    kinds, main = list(rows.bus_carrier), main_kind(n)
    return main if main in kinds or not kinds else str(kinds[0])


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


def exchanges(n: pypsa.Network, limit: int, index: int | None = None) -> list[Exchange]:
    """What composites exchange with the network, at one snapshot or in all of them."""
    known = facts(n)
    rows = known.rows[known.rows.crosses]
    if rows.empty:
        return []
    if index is None:
        values = known.balance[rows.index].fillna(0.0)
    else:
        values = pd.Series(0.0, index=rows.index)
        for key, at in rows.groupby(["type", "port"]):
            type_, port = map(str, cast(Any, key))
            c = components(n, type_)
            now = output(n, type_, f"p{port}").iloc[index].reindex(at.name).to_numpy()
            if type_ in n.branch_components:
                sign: Any = -1.0
            else:
                sign = c.static.sign[at.name].to_numpy() if "sign" in c.static else 1.0
            values[at.index] = np.nan_to_num(now) * sign
    sums = values.groupby([rows.composite, rows.bus], sort=False).sum()
    amounts = rows.drop_duplicates("bus").set_index("bus").unit
    found: list[Exchange] = []
    for pair, value in sums.head(limit).items():
        composite, bus = cast(tuple[str, str], pair)
        unit = amounts[bus] if index is None else units.rate(amounts[bus])
        found.append(
            {
                "composite": composite,
                "bus": bus,
                "amount": to_json(value),
                "unit": unit,
            }
        )
    return found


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
        rates = units.of_buses(n, c.static.bus0).map(units.rate)
        loading = used.abs() / capacity.where(capacity > 0)
        branches += [
            {
                "type": type_,
                "name": name,
                "unit": rates[name],
                "power": to_json(p),
                "loading": to_json(share),
            }
            for name, p, share in zip(power.index, power, loading, strict=True)
        ]
    branches.sort(key=lambda b: -(b["loading"] or 0))
    prices = output(n, "Bus", "marginal_price").iloc[index].sort_values(ascending=False)
    amounts = units.of_buses(n, n.buses.index.to_series()).to_dict()
    return {
        "index": index,
        "snapshot": snapshot_label(n.snapshots[index]),
        "branches": branches[:limit],
        "buses": [
            {"name": name, "unit": amounts[name], "price": to_json(price)}
            for name, price in prices.head(limit).items()
        ],
        "exchanges": exchanges(n, limit, index),
    }
