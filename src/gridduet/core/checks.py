"""Find what is allowed in a network, but hardly what its author means.

Such as a limit that covers nothing. PyPSA optimizes these networks without a word, so
the results look right. Nothing here changes the network.
"""

import difflib
import re
from collections.abc import Iterable, Iterator
from typing import Any, Literal, NotRequired, TypedDict, cast

import numpy as np
import pandas as pd
import pypsa
from scipy.sparse import coo_array, csr_array
from scipy.sparse.csgraph import connected_components

from gridduet.core import grid, overrides, parts
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.technology import find

Subject = Literal["limit", "constraint", "component", "supply"]
MOST_NAMES = 3
"""In a sentence. The rest is counted."""
COMPARED = re.compile(r"(\w+)\]?\s*==\s*'((?:\\.|[^'\\])*)'")
"""A label in an expression of PyPSA, such as `generators_carrier == 'gas'`."""
SINGULAR: dict[str, ComponentType] = {
    known.plural.removesuffix("es" if type_ in {"Bus", "Process"} else "s"): type_
    for type_, known in CATALOGUE.items()
}
"""How PyPSA calls the dimension of each type."""
LIMITED: dict[str, tuple[ComponentType, ...]] = {
    "primary_energy": ("Generator", "StorageUnit", "Store"),
    "operational_limit": ("Generator", "StorageUnit", "Store"),
    "transmission_volume_expansion_limit": ("Line", "Link"),
    "transmission_expansion_cost_limit": ("Line", "Link"),
}
"""The types that each kind of limit counts. The others count all types."""
NEEDS_EXPANSION = {
    "transmission_volume_expansion_limit",
    "transmission_expansion_cost_limit",
    "tech_capacity_expansion_limit",
}
WHAT = {
    "operational_limit": "generator or storage",
    "transmission_volume_expansion_limit": "line or link",
    "transmission_expansion_cost_limit": "line or link",
}
"""What each kind counts, in words."""
KINDS = {*LIMITED, *NEEDS_EXPANSION, "flow_based"}
"""All that PyPSA knows. It says nothing about others, and leaves them out."""
MOST_HOURS = 1000
"""To look at the supply in, so that a large network takes no long time."""
PROFILES = ("p_max_pu", "p_set")
MISSING = 1e-6
"""How much of the demand has to be missing at least."""


class Factor(TypedDict):
    carrier: str
    value: float


class Coverage(TypedDict):
    """What a limit of the whole network counts."""

    name: str
    components: int
    factors: list[Factor]
    """What each unit of a carrier counts, for a limit such as one for CO2."""


Topic = tuple[str, str, str]


class Oddity(TypedDict):
    about: Subject
    name: str
    """Of the limit, the custom constraint, the component or the bus."""
    type: NotRequired[ComponentType]
    """Of the component."""
    names: NotRequired[list[str]]
    """All that it is about, if there can be several."""
    text: str


def named(names: Iterable[Any]) -> str:
    """The first ones, and how many more there are."""
    texts = [str(name) for name in names]
    more = len(texts) - MOST_NAMES
    return ", ".join(texts[:MOST_NAMES]) + (f" and {more} more" if more > 0 else "")


def closest(name: str, known: Iterable[Any]) -> str | None:
    """Another way to write it, or the most similar name."""
    lower = {str(each).lower(): str(each) for each in known if str(each)}
    found = difflib.get_close_matches(name.lower(), list(lower), 1)
    return lower[found[0]] if found else None


def did_you_mean(name: str, known: Iterable[Any]) -> str:
    match = closest(name, known)
    return f" Did you mean '{match}'?" if match else ""


def coverage(n: pypsa.Network) -> list[Coverage]:
    """How many components each limit counts. `n` has one scenario."""
    return [
        covered(n, str(name), row)
        for name, row in n.c.global_constraints.static.iterrows()
    ]


def covered(n: pypsa.Network, name: str, row: pd.Series) -> Coverage:
    kind, attribute = str(row["type"]), str(row["carrier_attribute"])
    types: Iterable[ComponentType] = LIMITED.get(kind, tuple(CATALOGUE))
    if kind not in KINDS:
        types = ()
    factors: list[Factor] = []
    carriers: set[str]
    if kind == "primary_energy":
        table = n.c.carriers.static
        values = table[attribute] if attribute in table else pd.Series(dtype=float)
        values = pd.to_numeric(values, errors="coerce").fillna(0.0)
        factors = [
            {"carrier": str(carrier), "value": float(value)}
            for carrier, value in values.items()
            if value != 0.0
        ]
        carriers = {factor["carrier"] for factor in factors}
    else:
        carriers = {
            part.strip() for part in re.sub(r"[\[\]()]", "", attribute).split(",")
        }
    number = 0
    for type_ in types:
        table = grid.components(n, type_).static
        if "carrier" not in table or type_ in {"Bus", "Load"}:
            continue
        found = table["carrier"].isin(carriers)
        if kind in NEEDS_EXPANSION:
            found &= extendable(n, type_)
        if kind == "tech_capacity_expansion_limit" and has_text(row["bus"]):
            # A link counts at its first bus only.
            found &= table["bus" if "bus" in table else "bus0"] == row["bus"]
        found &= is_there(n, type_, row["investment_period"])
        number += int(found.sum())
    return {"name": name, "components": number, "factors": factors}


def has_text(value: Any) -> bool:
    return pd.notna(value) and value != ""


def is_there(n: pypsa.Network, type_: ComponentType, period: float) -> pd.Series:
    """What is in use, in the period of a limit if it has one."""
    c = grid.components(n, type_)
    if is_unknown(n, period):
        return pd.Series(False, index=c.static.index)
    found = c.get_active_assets(int(period) if pd.notna(period) else None)
    return cast(pd.Series, found).astype(bool)


def is_unknown(n: pypsa.Network, period: float) -> bool:
    return bool(pd.notna(period) and period not in n.investment_periods)


def extendable(n: pypsa.Network, type_: ComponentType) -> pd.Series:
    table = grid.components(n, type_).static
    for column in ("p_nom_extendable", "s_nom_extendable", "e_nom_extendable"):
        if column in table:
            return table[column].astype(bool)
    return pd.Series(False, index=table.index)


def check_limits(n: pypsa.Network) -> Iterator[Oddity]:
    table = n.c.global_constraints.static
    custom = " ".join(overrides.to_yaml(p) for p in overrides.patches(n).values())
    for found in coverage(n):
        if found["components"]:
            continue
        row = table.loc[found["name"]]
        kind, attribute = str(row["type"]), str(row["carrier_attribute"])
        if kind not in KINDS:
            # A custom constraint can give it a meaning.
            if not any(f"'{each}'" in custom for each in (kind, found["name"]) if each):
                yield {
                    "about": "limit",
                    "name": found["name"],
                    "text": unknown_kind(n, found["name"], kind, attribute),
                }
            continue
        if is_unknown(n, cast(float, row.investment_period)):
            if not len(n.investment_periods):
                text = f"{found['name']} stops every run: it is for "
                text += f"{row.investment_period:.0f}, but the network has no "
                text += "investment periods."
                yield {"about": "limit", "name": found["name"], "text": text}
                continue
            why = f"{row.investment_period:.0f} is no investment period of the network"
        elif kind == "primary_energy" and not found["factors"]:
            why = f"no carrier has a value for {attribute}"
        elif kind == "primary_energy":
            carriers = named(factor["carrier"] for factor in found["factors"])
            why = "no active generator or storage has a carrier with "
            why += f"{attribute} ({carriers})"
        elif kind == "flow_based":
            continue
        elif attribute:
            is_elsewhere = kind == "tech_capacity_expansion_limit" and has_text(row.bus)
            if is_elsewhere and row.bus not in n.c.buses.static.index:
                why = f"there is no bus '{row.bus}'."
                why += did_you_mean(str(row.bus), n.c.buses.static.index)
                yield limits_nothing(found["name"], why)
                continue
            why = f"no active {WHAT.get(kind, 'component')} "
            if kind in NEEDS_EXPANSION:
                why += "that can expand "
            if is_elsewhere:
                why += f"at {row.bus} "
            why += f"has the carrier '{attribute}'"
            if attribute not in used_carriers(n):
                why += "." + did_you_mean(attribute, used_carriers(n))
        else:
            why = "it names no carrier"
        yield limits_nothing(found["name"], why)


def limits_nothing(name: str, why: str) -> Oddity:
    text = f"{name} limits nothing: {why.removesuffix('.')}"
    text += "" if why.endswith("?") else "."
    return {"about": "limit", "name": name, "text": text}


def unknown_kind(n: pypsa.Network, name: str, kind: str, attribute: str) -> str:
    text = f"{name} limits nothing: "
    if kind:
        text += f"PyPSA does not know its type '{kind}', and optimizes without it."
    else:
        text += "it has no type, and PyPSA optimizes without it."
    values = n.c.carriers.static.get(attribute)
    if match := did_you_mean(kind, KINDS):
        return text + match
    if values is not None:
        counted = pd.to_numeric(values, errors="coerce").fillna(0.0)
        if (counted != 0).any():
            text += " With the type 'primary_energy', it would count "
            text += f"{attribute} of {named(counted.index[counted != 0])}."
    return text


def check_double(n: pypsa.Network) -> Iterator[Oddity]:
    """Fuels whose emissions a limit counts twice.

    A network can bring its emissions to a store, which counts with a negative value
    for what is added to it. A value for the fuel itself then counts the same again.
    """
    periods = n.c.global_constraints.static.investment_period
    for limit in coverage(n):
        factors = {each["carrier"]: each["value"] for each in limit["factors"]}
        period = cast(float, periods[limit["name"]])
        tracked = counted(
            n, ("Store",), {c for c, v in factors.items() if v < 0}, period
        )
        sources = counted(
            n,
            LIMITED["primary_energy"],
            {carrier for carrier, value in factors.items() if value > 0},
            period,
        )
        if tracked.empty or sources.empty:
            continue
        ports = exchanged(n, period)
        if ports.empty:
            continue
        gives, takes = ports[ports.rate > 0], ports[ports.rate < 0]
        moves = transport(n, ports)
        # What comes to another place for CO2 can get to the store from there.
        back = moves.rename(columns={"start": "end", "end": "start"})
        air = gives[gives.bus.isin(reach(set(tracked.bus), back))]
        emits = takes.unit.isin(air.unit)
        pipes = moves[~moves.index.isin(air.unit)]
        others = takes[~emits & ~takes.unit.isin(pipes.index)]
        whole: list[str] = []
        ends: set[str] = set()
        for fuel, buses in sources.groupby("carrier").bus:
            reached = reach(set(buses), pipes)
            # What a plant needs besides its fuel is not what it burns.
            burnt = takes[emits & takes.is_main & takes.bus.isin(reached)]
            if burnt.empty:
                continue
            stores = reach(set(air.bus[air.unit.isin(burnt.unit)]), moves)
            stores &= set(tracked.bus)
            rest = [name for _, name in others.unit[others.bus.isin(reached)]]
            rest += users(n, reached, period)
            if not rest:
                whole.append(str(fuel))
                ends |= stores
                continue
            plants = list(dict.fromkeys(name for _, name in burnt.unit))
            rest = list(dict.fromkeys(rest))
            text = f"{limit['name']} counts a part of {fuel} twice: once as a fuel, "
            text += f"and once more at {named(sorted(stores))}, where {named(plants)} "
            text += f"{'brings' if len(plants) == 1 else 'bring'} what comes from it. "
            text += f"But {named(rest)} {'takes' if len(rest) == 1 else 'take'} "
            text += f"{fuel} as well, and {'brings' if len(rest) == 1 else 'bring'} "
            text += "nothing there. If that emits anything, let a link bring it "
            text += f"to the store first. Then set the value of {fuel} to 0."
            yield {"about": "limit", "name": limit["name"], "text": text}
        if whole:
            yield {
                "about": "limit",
                "name": limit["name"],
                "text": f"{limit['name']} counts {named(whole)} twice: once as a fuel, "
                f"and once more at {named(sorted(ends))}, where links bring what it "
                "emits. Set the value of "
                f"{'this fuel' if len(whole) == 1 else 'these fuels'} to 0.",
            }


def counted(
    n: pypsa.Network,
    types: Iterable[ComponentType],
    carriers: set[str],
    period: float,
) -> pd.DataFrame:
    """The bus and the carrier of all with these carriers that adds to a limit."""
    tables = []
    # A limit counts all periods as one only if each has the same weight.
    years = n.investment_period_weightings["years"]
    is_all = bool(pd.isna(period) and years.nunique() <= 1)
    for type_ in types:
        table = grid.components(n, type_).static
        is_in = table.carrier.isin(carriers) & is_there(n, type_, period)
        for attr, start in (
            ("e_cyclic", "e_initial_per_period"),
            ("cyclic_state_of_charge", "state_of_charge_initial_per_period"),
        ):
            # It ends as it began, so all that it gives and takes is zero in sum.
            if attr in table and is_all:
                is_cyclic = table[attr].astype(bool)
                if len(n.investment_periods):
                    # PyPSA then starts each period anew.
                    is_cyclic &= ~table[start].astype(bool)
                is_in &= ~is_cyclic
            if attr in table and len(n.investment_periods):
                is_in &= ~table[f"{attr}_per_period"].astype(bool)
        tables.append(table.loc[is_in, ["bus", "carrier"]])
    return pd.concat(tables)


def exchanged(n: pypsa.Network, period: float) -> pd.DataFrame:
    """What each link or process gives to each of its buses, or takes with a rate < 0.

    `is_main` is the first bus of a link, and what a process takes most of.
    """
    found: list[pd.DataFrame] = []
    for type_ in cast(tuple[ComponentType, ...], ("Link", "Process")):
        c = grid.components(n, type_)
        table = c.static[is_there(n, type_, period)]
        for end in filter(re.compile(r"bus\d+").fullmatch, table.columns):
            port = end[3:]
            if type_ == "Link" and port == "0":
                rate = pd.Series(-1.0, index=table.index)
            else:
                attr = f"efficiency{port if port != '1' else ''}"
                attr = attr if type_ == "Link" else f"rate{port}"
                if attr not in table:
                    continue
                rate = table[attr].astype(float).copy()
                series = c.dynamic.get(attr)
                if series is not None:
                    varying = series.columns.intersection(table.index)
                    rate.loc[varying] = series[varying].mean()
            units = [(type_, name) for name in table.index]
            values = {"unit": units, "bus": table[end].array, "rate": rate.array}
            found.append(
                pd.DataFrame(values).assign(
                    is_link=type_ == "Link", is_first=end == "bus0"
                )
            )
    ports = pd.concat(found, ignore_index=True)
    ports = ports[ports.bus.notna() & (ports.bus != "")]
    is_link = ports.is_link
    most = ports.rate.groupby(ports.unit).transform("min")
    return ports.assign(is_main=ports.is_first.where(is_link, ports.rate == most))


def transport(n: pypsa.Network, ports: pd.DataFrame) -> pd.DataFrame:
    """The ends of links that only move something, such as pipelines.

    One that works in both directions is there twice.
    """
    carriers = n.c.buses.static.carrier
    links = ports[ports.is_link]
    start = links[links.is_first].set_index("unit").bus
    gives = links[~links.is_first & (links.rate > 0)].drop_duplicates("unit")
    end = gives.set_index("unit").bus
    pipes = pd.DataFrame({"start": start, "end": end}).dropna()
    what = pipes.start.map(carriers)
    # This is what a bus has if nobody says what it is for.
    pipes = pipes[(what == pipes.end.map(carriers)) & ~what.isin(["AC", ""])]
    least = extreme(n, "Link", "p_min_pu", "min")
    backwards = {("Link", name) for name in grid.names(n, "Link")[least < 0]}
    back = pipes[pipes.index.isin(backwards)]
    return pd.concat([pipes, back.rename(columns={"start": "end", "end": "start"})])


def reach(buses: set[str], pipes: pd.DataFrame) -> set[str]:
    """Where something can get to from these buses."""
    found = set(buses)
    while new := set(pipes.end[pipes.start.isin(found)]) - found:
        found |= new
    return found


def users(n: pypsa.Network, buses: set[str], period: float) -> list[str]:
    """What uses these buses, or brings away what is there, but is no link."""
    found: list[str] = []
    for type_ in cast(tuple[ComponentType, ...], ("Load", "Line", "Transformer")):
        table = grid.components(n, type_).static
        ends = [end for end in ("bus", "bus0", "bus1") if end in table]
        is_at = table[ends].isin(buses).any(axis=1) & is_there(n, type_, period)
        found += [str(name) for name in table.index[is_at]]
    return found


def used_carriers(
    n: pypsa.Network, types: Iterable[ComponentType] = tuple(CATALOGUE)
) -> set[str]:
    found: set[str] = set()
    for type_ in types:
        table = grid.components(n, type_).static
        if "carrier" in table:
            found |= set(table["carrier"].astype(str))
    return found - {""}


def check_constraints(n: pypsa.Network) -> Iterator[Oddity]:
    """Labels that no component has. The constraint then holds for nothing."""
    for name, patch in overrides.patches(n).items():
        text = overrides.to_yaml(patch)
        for key, quoted in dict.fromkeys(COMPARED.findall(text)):
            label = quoted.replace("\\'", "'").replace("\\\\", "\\")
            if key == "carrier" or key.endswith("_carrier"):
                types = [
                    type_
                    for type_, known in CATALOGUE.items()
                    if re.search(rf"\b{known.plural}_", text)
                ]
                carriers = used_carriers(n, types or tuple(CATALOGUE))
                if label in carriers:
                    continue
                what = (
                    CATALOGUE[types[0]].plural.replace("_", " ")
                    if len(types) == 1
                    else "components"
                )
                why = f"no {what} have the carrier '{label}'."
                why += did_you_mean(label, carriers)
            elif key in SINGULAR:
                known_names = grid.names(n, SINGULAR[key])
                if label in known_names:
                    continue
                why = f"there is no {key.replace('_', ' ')} '{label}'."
                why += did_you_mean(label, known_names)
            else:
                continue
            yield {
                "about": "constraint",
                "name": name,
                "text": f"{name} may have no effect: {why}",
            }


def without_profile(n: pypsa.Network) -> pd.DataFrame:
    """Generators that should follow the weather or a plan, but are always available."""
    c = n.c.generators
    table = c.static
    series, fixed = (c.dynamic.get(attr, pd.DataFrame()) for attr in PROFILES)
    profiled = table.index.isin(series.columns)
    with_profile = set(table.carrier[profiled]) - {""}
    carriers = table.carrier.astype(str)
    varies = carriers.isin(with_profile) | carriers.map(is_variable).astype(bool)
    is_fixed = table.p_set.notna() | table.index.isin(fixed.columns)
    is_there = table.active.astype(bool) & (table.p_max_pu == 1.0)
    return table[varies & ~profiled & ~is_fixed & is_there]


def is_variable(carrier: str) -> bool:
    return find(carrier, "weather") is not None


def check_components(
    n: pypsa.Network, only: set[str] | None = None, known: Iterable[str] = ()
) -> Iterator[Oddity]:
    """Generators that depend on the weather, but do not follow it.

    Without those that are `known` already.
    """
    # One snapshot can stand for anything.
    if n.c.generators.static.empty or len(n.snapshots) < 2:
        return
    table = without_profile(n)
    if only is not None:
        table = table[table.index.isin(only)]
    table = table[~table.index.isin(list(known))]
    for carrier, rows in table.groupby("carrier", sort=False):
        names = [str(name) for name in rows.index]
        one = len(names) == 1
        who = (
            names[0]
            if one
            else f"{len(names)} generators with the carrier '{carrier}' "
            f"({named(names)})"
        )
        text = f"{who} {'has' if one else 'have'} no profile, "
        if not is_variable(str(carrier)):
            text += f"unlike others with the carrier '{carrier}', "
        text += f"so {'it' if one else 'they'} can produce at full power in each hour"
        if find(str(carrier), "weather") == "wind or sun":
            text += ", also at night or without wind"
        text += "."
        free = rows.p_nom_extendable.astype(bool) & (rows.capital_cost == 0)
        if (free & np.isinf(rows.p_nom_max)).any():
            text += f" {'It' if one else 'Some'} can also expand "
            text += "without a cost or a limit."
        yield {
            "about": "component",
            "type": "Generator",
            "name": names[0],
            "names": names,
            "text": text,
        }


def check_supply(n: pypsa.Network) -> Iterator[Oddity]:
    """Buses, and grids of lines, whose demand is above all that can reach them.

    This only finds what is impossible for sure. A link can bring all it can carry.
    """
    loads = n.c.loads.static
    buses = n.c.buses.static.index
    if loads.empty or buses.empty:
        return
    hours = chosen_hours(n)
    taken = times(-loads["sign"] * loads.active, over_time(n, "Load", "p_set", hours))
    needed = at_buses(n, "Load", taken, buses, hours)
    here = available(n, buses, hours)
    links = [
        (type_, end)
        for type_ in ("Link", "Process")
        for end in grid.components(n, type_).static  # type: ignore[arg-type]
        if re.fullmatch(r"bus\d*", str(end))
    ]
    alone = np.arange(len(buses))
    grids = grids_of(n, buses)
    told: set[int] = set()
    for areas in (alone, grids):
        size = int(areas.max()) + 1
        brought = np.zeros(size)
        for type_ in ("Line", "Transformer"):
            table = grid.components(n, type_).static  # type: ignore[arg-type]
            ends = [areas[positions(buses, table[end])] for end in ("bus0", "bus1")]
            carried = np.where(ends[0] != ends[1], capacity_of_lines(n, type_), 0.0)  # type: ignore[arg-type]
            for end in ends:
                np.add.at(brought, end, carried)
        for type_, end in links:
            # Some give more than they take, such as heat pumps and processes.
            at = positions(buses, grid.components(n, type_).static[end])  # type: ignore[arg-type]
            brought[areas[at[at >= 0]]] = np.inf
        demand, supply = (total(values, areas, size) for values in (needed, here))
        missing = demand - supply - brought
        for area in np.flatnonzero(missing.max(axis=0) > MISSING * demand.max()):
            inside = np.flatnonzero(areas == area)
            if told & set(inside):
                continue
            told |= set(inside)
            hour = int(missing[:, area].argmax())
            first = str(buses[inside[0]])
            where = first if len(inside) == 1 else f"The grid of {named(buses[inside])}"
            most = supply[hour, area] + brought[area]
            yield {
                "about": "supply",
                "name": first,
                "text": f"{where} needs {demand[hour, area]:,.0f} at "
                f"{grid.snapshot_label(hours[hour])}, but at most {most:,.0f} "
                "can be produced there or reach it.",
            }


def chosen_hours(n: pypsa.Network) -> pd.Index:
    """All, or for a long time those with the highest demand and some between them."""
    if len(n.snapshots) <= MOST_HOURS:
        return n.snapshots
    fixed = n.c.loads.dynamic.p_set.sum(axis=1).to_numpy()
    highest = np.argsort(-fixed, kind="stable")[: MOST_HOURS // 2]
    between = np.linspace(0, len(n.snapshots) - 1, MOST_HOURS // 2).astype(int)
    return n.snapshots[np.union1d(highest, between)]


def largest(n: pypsa.Network, type_: ComponentType, attr: str) -> np.ndarray:
    """The capacity of each, or how far it can expand."""
    table = grid.components(n, type_).static
    size = table[attr].where(~extendable(n, type_), table[f"{attr}_max"])
    return size.where(table.active.astype(bool), 0.0).to_numpy(float)


def extreme(n: pypsa.Network, type_: ComponentType, attr: str, how: str) -> np.ndarray:
    """The highest ("max") or lowest ("min") value of each at any time."""
    c = grid.components(n, type_)
    found = c.static[attr].copy()
    series = c.dynamic[attr]
    known = series.columns.intersection(found.index)
    if len(known):
        found.loc[known] = series[known].agg(how)
    return found.to_numpy(float)


def capacity_of_lines(n: pypsa.Network, type_: ComponentType) -> np.ndarray:
    """The most that each can carry at any time. It can be rated above its capacity."""
    return times(largest(n, type_, "s_nom"), extreme(n, type_, "s_max_pu", "max"))


def times(size: Any, share: Any) -> np.ndarray:
    """Nothing is available of what could be endless, too."""
    with np.errstate(invalid="ignore"):
        return np.nan_to_num(
            np.asarray(size) * np.asarray(share), posinf=np.inf, neginf=-np.inf
        )


def at_buses(
    n: pypsa.Network,
    type_: ComponentType,
    values: np.ndarray,
    buses: pd.Index,
    hours: pd.Index,
) -> np.ndarray:
    """The values of each component over time, summed up at each bus."""
    c = grid.components(n, type_)
    if n.has_periods:
        # What is built later or gone already is no help.
        values = times(values, c.get_activity_mask(hours).to_numpy())
    return total(values, positions(buses, c.static.bus), len(buses))


def over_time(
    n: pypsa.Network, type_: ComponentType, attr: str, hours: pd.Index
) -> np.ndarray:
    each: Any = n.get_switchable_as_dense(type_, attr, cast(Any, hours))
    return np.asarray(each.to_numpy(float))


def available(n: pypsa.Network, buses: pd.Index, hours: pd.Index) -> np.ndarray:
    """The most power that can be produced or taken out of storage at each bus."""
    found = np.zeros((len(hours), len(buses)))
    for type_ in ("Generator", "StorageUnit"):
        table = grid.components(n, type_).static  # type: ignore[arg-type]
        if table.empty:
            continue
        size = largest(n, type_, "p_nom") * table["sign"].to_numpy(float)  # type: ignore[arg-type]
        # With a negative sign, the lower limit is the most that it gives.
        limits = [
            times(size, over_time(n, type_, attr, hours))  # type: ignore[arg-type]
            for attr in ("p_max_pu", "p_min_pu")
        ]
        gives = np.maximum(0.0, np.maximum(*limits))
        found += at_buses(n, type_, gives, buses, hours)  # type: ignore[arg-type]
    if len(n.c.stores.static):
        found += at_buses(n, "Store", output_of_stores(n, hours), buses, hours)
    return found


def output_of_stores(n: pypsa.Network, hours: pd.Index) -> np.ndarray:
    """A full store can empty itself within one snapshot, unless it is slower."""
    stores = n.c.stores.static
    size = largest(n, "Store", "e_nom")
    length = n.snapshot_weightings.stores.loc[hours].to_numpy(float)[:, None]
    highest = times(size, extreme(n, "Store", "e_max_pu", "max"))
    full = np.fmax(highest, stores.e_initial.to_numpy(float))
    # Some can owe energy.
    empty = np.minimum(0.0, times(size, extreme(n, "Store", "e_min_pu", "min")))
    output = (full - empty) / length + over_time(n, "Store", "inflow", hours)
    slowest = stores.max_hours.replace(0.0, np.inf).to_numpy(float)
    # Without a limit of the size and the power, this is unknown and not used below.
    with np.errstate(invalid="ignore"):
        power = times(size / slowest, extreme(n, "Store", "p_max_pu", "max"))
    output = np.where(np.isfinite(slowest), np.minimum(output, power), output)
    sign = stores["sign"].to_numpy(float)
    # With a negative sign it gives what it charges, which its losses can increase.
    output = np.where(sign < 0, times(size, np.inf), times(output, sign))
    return times(output, stores.active.to_numpy(float))


def positions(buses: pd.Index, names: Any) -> np.ndarray:
    """Where each name is in the buses, or -1."""
    return np.asarray(buses.get_indexer(names))


def total(values: np.ndarray, areas: np.ndarray, size: int) -> np.ndarray:
    """Add up the columns of each area. A place that is not there has a negative one."""
    known = areas >= 0
    ones = np.ones(int(known.sum()))
    where = csr_array((ones, (np.flatnonzero(known), areas[known])), (len(areas), size))
    return np.asarray(values @ where)


def grids_of(n: pypsa.Network, buses: pd.Index) -> np.ndarray:
    """The number of the grid that each bus belongs to. Links connect no grids."""
    tables = [n.c.lines.static, n.c.transformers.static]
    ends = [
        np.concatenate([positions(buses, table[end]) for table in tables])
        for end in ("bus0", "bus1")
    ]
    known = (ends[0] >= 0) & (ends[1] >= 0)
    pairs = coo_array(
        (np.ones(known.sum()), (ends[0][known], ends[1][known])),
        shape=(len(buses), len(buses)),
    )
    return np.asarray(connected_components(pairs, directed=False)[1])


def about(n: pypsa.Network, names: Iterable[str]) -> list[str]:
    """What stands out of these components and custom constraints, in words."""
    wanted = set(names)
    n = first_scenario(n)
    found = [
        each
        for look in (check_limits, check_double, check_constraints)
        for each in look(n)
    ]
    return [each["text"] for each in found if each["name"] in wanted] + [
        each["text"] for each in check_components(n, wanted)
    ]


def first_scenario(n: pypsa.Network) -> pypsa.Network:
    return parts.one_scenario(n, n.scenarios[0]) if n.has_scenarios else n


def check(n: pypsa.Network) -> list[Oddity]:
    """All that stands out. What is the same in several scenarios is only said once."""
    return [found for _, found in topics(n)]


def topics(n: pypsa.Network, known: Iterable[str] = ()) -> list[tuple[Topic, Oddity]]:
    """What stands out, and what it is about, without generators that are `known`."""
    found: list[tuple[Topic, Oddity]] = []
    names = set(known)
    for scenario in n.scenarios if n.has_scenarios else [None]:
        one = parts.one_scenario(n, scenario)
        told = {about for about, _ in found}
        new = [
            (topic(each), each)
            for look in (check_limits, check_double, check_constraints, check_supply)
            for each in look(one)
            if topic(each) not in told
        ]
        new += [(topic(each), each) for each in check_components(one, known=names)]
        names |= {name for _, each in new for name in each.get("names", [])}
        if scenario is not None and scenario != n.scenarios[0]:
            for _, each in new:
                each["text"] = f"In {scenario}: {each['text']}"
        found += new
    return found


def topic(found: Oddity) -> Topic:
    """What stays the same if only the numbers change."""
    detail = found["text"]
    if found["about"] == "supply":
        # A place can have too little itself, or its whole grid.
        detail = "grid" if detail.startswith("The grid of") else ""
    return found["about"], found["name"], detail


def new_since(old: pypsa.Network, new: pypsa.Network) -> list[str]:
    """What stands out in a changed network, but did not before, in words."""
    before = topics(old)
    told = {about for about, _ in before}
    names = {name for _, each in before for name in each.get("names", [])}
    # The names of the generators are compared, because their list can change.
    return [
        each["text"]
        for about, each in topics(new, names)
        if "names" in each or about not in told
    ]
