"""Find what is allowed in a network, but hardly what its author means.

Such as a limit that covers nothing. PyPSA optimizes these networks without a word, so
the results look right. Nothing here changes the network.
"""

import difflib
import re
from collections.abc import Callable, Iterable, Iterator
from typing import Any, Literal, NotRequired, TypedDict, cast

import numpy as np
import pandas as pd
import pypsa
from scipy.sparse import coo_array, csr_array
from scipy.sparse.csgraph import connected_components

from gridduet.core import grid, overrides, parts
from gridduet.core.catalogue import CATALOGUE, ComponentType

Subject = Literal["limit", "constraint", "component", "supply"]
MOST_NAMES = 3
"""In a sentence. The rest is counted."""
VARIABLE = re.compile(
    r"\b(wind|solar|pv|photovoltaics?|onwind|offwind|onshore|offshore|csp|ror"
    r"|run.of.river|wave|tidal)\b",
    re.IGNORECASE,
)
"""Carriers whose generators depend on the weather."""
COMPARED = re.compile(r"(\w+)\]?\s*[!=]=\s*'((?:\\.|[^'\\])*)'")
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
MOST_HOURS = 1000
"""To look at the supply in, so that a large network takes no long time."""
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


class Oddity(TypedDict):
    about: Subject
    name: str
    """Of the limit, the custom constraint, the component or the bus."""
    type: NotRequired[ComponentType]
    """Of the component."""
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
        number += int(found.sum())
    return {"name": name, "components": number, "factors": factors}


def extendable(n: pypsa.Network, type_: ComponentType) -> pd.Series:
    table = grid.components(n, type_).static
    for column in ("p_nom_extendable", "s_nom_extendable", "e_nom_extendable"):
        if column in table:
            return table[column].astype(bool)
    return pd.Series(False, index=table.index)


def check_limits(n: pypsa.Network) -> Iterator[Oddity]:
    table = n.c.global_constraints.static
    for found in coverage(n):
        if found["components"]:
            continue
        row = table.loc[found["name"]]
        kind, attribute = str(row["type"]), str(row["carrier_attribute"])
        if kind == "primary_energy" and not found["factors"]:
            why = f"no carrier has a value for {attribute}"
        elif kind == "primary_energy":
            carriers = named(factor["carrier"] for factor in found["factors"])
            why = f"no generator or storage has a carrier with {attribute} ({carriers})"
        elif kind == "flow_based":
            continue
        elif attribute:
            what = (
                "component that can expand" if kind in NEEDS_EXPANSION else "component"
            )
            why = f"no {what} has the carrier '{attribute}'"
            why += "." + did_you_mean(attribute, used_carriers(n))
        else:
            why = "it names no carrier"
        yield {
            "about": "limit",
            "name": found["name"],
            "text": f"{found['name']} limits nothing: {why.removesuffix('.')}"
            + ("" if why.endswith("?") else "."),
        }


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


def check_components(
    n: pypsa.Network, only: set[str] | None = None
) -> Iterator[Oddity]:
    """Generators that depend on the weather, but do not follow it."""
    c = n.c.generators
    table = c.static
    if table.empty:
        return
    series = c.dynamic.get("p_max_pu", pd.DataFrame())
    profiled = table.index.isin(series.columns)
    with_profile = set(table.carrier[profiled]) - {""}
    varies = table.carrier.isin(with_profile) | table.carrier.astype(str).str.contains(
        VARIABLE.pattern.replace("(", "(?:", 1), case=False, regex=True
    )
    constant = varies & ~profiled & table.active.astype(bool) & (table.p_max_pu == 1.0)
    for name in table.index[constant]:
        if only is not None and name not in only:
            continue
        row = table.loc[name]
        text = (
            f"{name} has no profile, so it can produce at full power in each hour, "
            "also at night or without wind."
            if VARIABLE.search(str(row.carrier))
            else f"{name} has no profile, unlike other generators with the carrier "
            f"'{row.carrier}', so it can produce at full power in each hour."
        )
        if row.p_nom_extendable and row.capital_cost == 0 and np.isinf(row.p_nom_max):
            text += " It can also expand without a cost or a limit."
        yield {
            "about": "component",
            "type": "Generator",
            "name": str(name),
            "text": text,
        }


def check_supply(n: pypsa.Network) -> Iterator[Oddity]:
    """Buses, and grids of lines, whose demand is above all that can reach them.

    This only finds what is impossible for sure. A link can bring all it can carry.
    """
    loads = n.c.loads.static
    if loads.empty:
        return
    buses = n.c.buses.static.index
    hours = chosen_hours(n)
    needed = -at_buses(n, "Load", "p_set", loads.sign * loads.active, buses, hours)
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
            carried = largest(n, type_, "s_nom") * (ends[0] != ends[1])  # type: ignore[arg-type]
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


def at_buses(
    n: pypsa.Network,
    type_: ComponentType,
    attr: str,
    size: Any,
    buses: pd.Index,
    hours: pd.Index,
) -> np.ndarray:
    """A series of each component times its size, summed up at each bus."""
    table = grid.components(n, type_).static
    if table.empty:
        return np.zeros((len(hours), len(buses)))
    each: Any = n.get_switchable_as_dense(type_, attr, cast(Any, hours))
    with np.errstate(invalid="ignore"):
        # Nothing is available of what could be endless, too.
        values = np.nan_to_num(each.to_numpy(float) * np.asarray(size), posinf=np.inf)
    return total(values, positions(buses, table.bus), len(buses))


def available(n: pypsa.Network, buses: pd.Index, hours: pd.Index) -> np.ndarray:
    """The most power that can be produced or taken out of storage at each bus."""
    generators = n.c.generators.static
    size = largest(n, "Generator", "p_nom") * generators.sign
    found = at_buses(n, "Generator", "p_max_pu", size, buses, hours)
    size = largest(n, "StorageUnit", "p_nom")
    found = found + at_buses(n, "StorageUnit", "p_max_pu", size, buses, hours)
    stores = n.c.stores.static
    if len(stores):
        length = n.snapshot_weightings.stores.loc[hours].to_numpy(float)[:, None]
        # A full store can empty itself within one snapshot, unless it is slower.
        slowest = stores.max_hours.replace(np.inf, 0.0).to_numpy(float)
        output = largest(n, "Store", "e_nom") / np.maximum(length, slowest)
        found = found + total(output, positions(buses, stores.bus), len(buses))
    return found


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


CHECKS: tuple[Callable[[pypsa.Network], Iterator[Oddity]], ...] = (
    check_limits,
    check_constraints,
    check_components,
    check_supply,
)


def about(n: pypsa.Network, names: Iterable[str]) -> list[str]:
    """What stands out of these components and custom constraints, in words."""
    wanted = set(names)
    return [
        f["text"] for f in check(n) if f["name"] in wanted and f["about"] != "supply"
    ]


def check(n: pypsa.Network) -> list[Oddity]:
    """All that stands out. Only the first scenario, in which the names are the same."""
    if n.has_scenarios:
        n = parts.one_scenario(n, n.scenarios[0])
    return [finding for find in CHECKS for finding in find(n)]
