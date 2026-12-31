"""Read the shapes of a network: areas such as countries or bidding zones.

PyPSA keeps them in `n.shapes` and leaves open what its columns mean. Here:

- `component` says what `idx` is a name of: a component type, such as `Bus`, or a column
  or group of the buses, such as `country`.
- `idx` is that name. The shape then stands for this component, or for all buses there.
- `type` is the layer that the shape is drawn in, such as `onshore`.

PyPSA-Eur leaves `component` empty for its countries. So without one, `type` can name
the column, or else the names in `idx` tell. A shape can also stand for nothing.
"""

from contextlib import suppress
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import grid, groups
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.digest import LOOKS

TYPES = {name: name for name in CATALOGUE} | {
    info.plural: name for name, info in CATALOGUE.items()
}
FOUND = 0.5
"""The share of the names that must exist to guess what they are names of."""


@dataclass(frozen=True)
class Layer:
    name: str
    refers_to: str | None
    """A component type, or a column or group of the buses."""
    rows: pd.DataFrame


def table(n: pypsa.Network) -> pd.DataFrame:
    """All shapes, with empty texts for what is not set."""
    found = groups.first_scenario(n, n.c.shapes.static)
    texts = {
        column: found[column].astype(object).where(found[column].notna(), "").map(str)
        for column in ("component", "idx", "type")
    }
    return found.assign(**texts)


def layers(n: pypsa.Network) -> list[Layer]:
    """The shapes by layer, in the order in which the network has them."""
    if n.c.shapes.static.empty:
        return []
    rows = table(n)
    kinds = rows[["component", "type"]].drop_duplicates()
    regions = regions_of(n)
    found: list[Layer] = []
    for component, type_ in kinds.itertuples(index=False):
        # Not `rows.type`, which is the kind of geometry.
        own = rows[(rows["component"] == component) & (rows["type"] == type_)]
        name = type_ or component or "shapes"
        if type_ and (kinds["type"] == type_).sum() > 1:
            name = f"{type_} ({component or 'other'})"
        found.append(Layer(name, reference(n, regions, component, type_, own), own))
    return found


def regions_of(n: pypsa.Network) -> dict[str, pd.Series]:
    """The label of each bus, for each group and each other column with text."""
    found: dict[str, pd.Series] = {}
    for group in groups.custom(n):
        # A group can be impossible to resolve, as in a cycle.
        with suppress(ValueError):
            if not groups.keys(n, group):
                found[group] = groups.belongs(n, "Bus", group)
    c = grid.components(n, "Bus")
    static = groups.first_scenario(n, c.static)
    for column in static.columns:
        is_own = column not in c.defaults.index or column == "location"
        if column in found or column in groups.TAGS or not is_own:
            continue
        values = static[column]
        if pd.api.types.is_string_dtype(values) or values.dtype == object:
            texts = values[values.notna()].map(str)
            found[str(column)] = texts[texts != ""]
    return found


def outer_buses(n: pypsa.Network) -> pd.DataFrame:
    """Those that can have an area. The buses inside a composite are where that is."""
    inner = {
        name
        for _, parts in groups.instances(n).values()
        for type_, name in parts
        if type_ == "Bus"
    }
    buses = groups.first_scenario(n, grid.components(n, "Bus").static)
    return buses[~buses.index.isin(inner)]


def has_place(places: pd.DataFrame) -> pd.Series:
    """Whether `x` and `y` are set. Zero is what a bus without coordinates has."""
    x, y = places.x.astype(float), places.y.astype(float)
    return x.abs().lt(np.inf) & y.abs().lt(np.inf) & (x.ne(0) | y.ne(0))


def reference(
    n: pypsa.Network,
    regions: dict[str, pd.Series],
    component: str,
    type_: str,
    rows: pd.DataFrame,
) -> str | None:
    if component in TYPES:
        return TYPES[component]
    if component in regions:
        return component
    if component:
        return None
    names = rows.idx[rows.idx != ""]
    if names.empty:
        return None
    if type_ in regions:
        return type_
    known = {"Bus": grid.names(n, "Bus"), **regions}
    shares = {key: names.isin(values).mean() for key, values in known.items()}
    best = max(shares, key=lambda key: shares[key])
    return best if shares[best] >= FOUND else None


def stands_for(
    n: pypsa.Network, layer: Layer, regions: dict[str, pd.Series]
) -> dict[str, list[groups.Member]]:
    """The components behind each name in `idx`, without those that do not exist."""
    names = layer.rows.idx.unique()
    if layer.refers_to is None:
        return {}
    if layer.refers_to in CATALOGUE:
        known = grid.names(n, layer.refers_to)
        return {name: [(layer.refers_to, name)] for name in names if name in known}
    labels = regions[layer.refers_to]
    buses = labels.index.to_series().groupby(labels).apply(list)
    return {
        name: [("Bus", str(bus)) for bus in buses[name]]
        for name in names
        if name in buses
    }


def follow_renames(n: pypsa.Network, refers_to: str, names: dict[str, str]) -> None:
    """Keep the shapes of what is about to get another name."""
    static = n.c.shapes.static
    for layer in layers(n):
        if layer.refers_to != refers_to:
            continue
        rows = layer.rows.index[layer.rows.idx.isin(names)]
        is_meant = static.index.get_level_values("name").isin(rows)
        static.loc[is_meant, "idx"] = static.loc[is_meant, "idx"].map(names)


def changes(old: pypsa.Network, new: pypsa.Network) -> list[str]:
    """What differs in the layers, in words."""
    before = {layer.name: layer.rows for layer in layers(old)}
    after = {layer.name: layer.rows for layer in layers(new)}
    found = [f"Without the shapes {name}" for name in before if name not in after]
    for name, rows in after.items():
        if name not in before:
            found.append(f"New shapes {name}: {len(rows)}")
        elif not rows.equals(before[name]):
            found.append(f"Changed shapes {name}")
    return found


def carry(source: pypsa.Network, target: pypsa.Network) -> bool:
    """Copy the shapes, and what the components are labelled with, to the results of a
    network. Returns whether a label has changed.

    Nothing else is touched, because the results have columns of their own, such as the
    shadow prices of custom constraints.
    """
    target.c.shapes.static = source.c.shapes.static.copy()
    is_changed = carry_groups(source, target)
    for group in groups.custom(source):
        old, new = target.groups[group].static, source.groups[group].static
        labels = new.drop(columns=duals(new))
        if not labels.equals(old.drop(columns=duals(old))):
            target.groups[group].static = labels.join(old[duals(old)])
            is_changed = True
    for type_ in CATALOGUE:
        c, other = grid.components(source, type_), grid.components(target, type_)
        own = label_columns(source, type_)
        gone = [x for x in label_columns(target, type_) if x not in own]
        if gone:
            other.static = other.static.drop(columns=gone)
            is_changed = True
        for column in own:
            # A run with scenarios returns the components in another order.
            values = c.static[column].reindex(other.static.index).fillna("")
            is_there = column in other.static
            if not is_there or not values.equals(other.static[column].fillna("")):
                other.static[column] = values
                is_changed = True
    return is_changed


def label_columns(n: pypsa.Network, type_: str) -> list[str]:
    """Also that of a group with the name of an attribute, such as `location`."""
    static = grid.components(n, type_).static
    looks = sorted(LOOKS) if type_ == "Carrier" else []
    found = [*looks, *groups.text_columns(n, type_), *groups.custom(n)]
    return [name for name in dict.fromkeys(found) if name in static]


def carry_groups(source: pypsa.Network, target: pypsa.Network) -> bool:
    """Give the results the same added groups, still without their labels.

    Returns whether they had others.
    """

    def definitions(n: pypsa.Network) -> list[tuple[str, list[str]]]:
        return [(name, groups.keys(n, name)) for name in groups.custom(n)]

    wanted, known = definitions(source), definitions(target)
    if wanted == known:
        return False
    tables = {name: target.groups[name] for name, _ in known}
    # A group comes after those that are its keys, and has to go before them.
    for name, _ in reversed(known):
        target.groups.remove(name)
    for name, keys in wanted:
        group = target.groups.add(name, keys=keys)
        if name in tables:
            group.static = tables[name].static
        origin = tables.get(name, source.groups[name])
        for attribute, series in origin.dynamic.items():
            group.dynamic[attribute] = series.copy()
    return True


def duals(table: pd.DataFrame) -> list[str]:
    """The columns in which PyPSA writes shadow prices."""
    return [column for column in table.columns if str(column).startswith("mu_")]
