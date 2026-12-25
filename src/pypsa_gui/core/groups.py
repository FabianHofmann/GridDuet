"""Read the groups and composites of a network, which PyPSA has from version 2 on.

A group is a table of labels, such as countries. A column with its name says to which
label a component belongs. Without one, a component belongs to the label of its bus.
Buses and carriers are groups too. PyPSA uses carriers for two things, so they are two
groups here: the energy carrier of a bus, such as AC or hydrogen, and the technology of
all else, such as wind. A composite is a set of components that model one technology.

Groups form a tree. An energy carrier has buses, and a bus has what is attached to it.
An added group can be inside another one: a table of countries with a column
`bidding_zone` puts each country into a zone.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pandas as pd
import pypsa
from pypsa._resolve import resolve
from pypsa.components.groups import Group

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import CATALOGUE
from pypsa_gui.core.grid import ActionError

BUILT_IN = {"bus_carrier": "Carrier", "bus": "Bus", "carrier": "Carrier"}
"""The groups whose labels are components as well, by their name in the statistics."""
FOLLOWS_BUS = {"Load", "Line", "Transformer"}
"""Types that often have the carrier of their bus, which is no technology then."""
NO_MEMBERS = {"Carrier", "GlobalConstraint"}
COMPOSITE = "composite"
"""The column with the composite that a component is part of."""

Member = tuple[str, str]
"""Type and name of a component."""


def custom(n: pypsa.Network) -> list[str]:
    """The names of the groups that the user has added."""
    return [
        group.name
        for group in n.groups
        if isinstance(group, Group) and group.name not in BUILT_IN
    ]


def keys(n: pypsa.Network, group: str) -> list[str]:
    """Other groups that together name a row of this one."""
    found = n.groups[group]
    return list(found.keys) if isinstance(found, Group) else []


def table(n: pypsa.Network, group: str) -> pd.DataFrame:
    """The labels of an added group with their values, in the first scenario."""
    require(n, group)
    return first_scenario(n, n.groups[group].static)


def require(n: pypsa.Network, group: str) -> None:
    if group not in custom(n):
        raise ActionError(f"There is no added group '{group}'.")


def first_scenario(n: pypsa.Network, data: Any) -> Any:
    if not n.has_scenarios:
        return data
    if len(data) == 0:
        return data.droplevel("scenario")
    return data.xs(n.scenarios[0], level="scenario")


def labels_of(n: pypsa.Network, group: str) -> pd.Index:
    if group == "bus":
        return grid.names(n, "Bus")
    if group in BUILT_IN:
        known = grid.names(n, "Carrier")
        energy = energy_carriers(n)
        if group == "bus_carrier":
            # Buses can have a carrier that is not in the table.
            missing = [name for name in energy.unique() if name not in known]
            return known[known.isin(energy)].append(pd.Index(missing, dtype=object))
        # One that nothing uses yet is here, so that each carrier is somewhere.
        technologies = members(n, "carrier")
        return known[~known.isin(energy) | known.isin(list(technologies))]
    return table(n, group).index


def energy_carriers(n: pypsa.Network) -> pd.Series:
    """The carrier of each bus that has one."""
    found = first_scenario(n, grid.components(n, "Bus").static).carrier
    return found[found.fillna("") != ""].astype(object)


def is_technology(n: pypsa.Network, type_: str, carriers: pd.Series) -> pd.Series:
    """Whether the carrier of each component says more than that of its bus."""
    if type_ not in FOLLOWS_BUS:
        return pd.Series(type_ != "Bus", index=carriers.index)
    c = grid.components(n, type_)
    bus = first_scenario(n, c.static)[grid.bus_columns(c)[0]].reindex(carriers.index)
    return carriers != bus.map(energy_carriers(n))


def belongs(n: pypsa.Network, type_: str, group: str) -> pd.Series:
    """The label of each component of a type, without those that have none."""
    c = grid.components(n, type_)
    if c.static.empty:
        return pd.Series(dtype=object)
    found = first_scenario(n, resolved(c, group))
    return found[found != ""]


def resolved(c: Any, group: str) -> pd.Series:
    """The label of each row of a table, or an empty text.

    This is the rule of PyPSA's statistics. A branch belongs to a label if both of its
    ends do.
    """
    try:
        found = resolve(c, group)
    except KeyError:
        columns = grid.bus_columns(c)
        found = resolve(c, group, columns[0].removeprefix("bus"))
        for column in columns[1:]:
            other = resolve(c, group, column.removeprefix("bus"))
            # Links and processes may leave further buses empty.
            found = found.where((found == other) | (c.static[column] == ""))
    return found.astype(object).where(found.notna(), "")


def inherited(c: Any, group: str) -> pd.Series:
    """The label that each component would have without one of its own."""
    own = c.static
    c.static = own.drop(columns=group)
    try:
        return resolved(c, group)
    finally:
        c.static = own


@contextmanager
def following_buses(n: pypsa.Network) -> Iterator[None]:
    """Keep what is at a bus in the group of the bus while the network changes.

    Once one component of a type has a label of its own, PyPSA reads the labels of all
    of this type from their column, and an empty one means none. So the others have the
    label of their bus there, which has to change with it.
    """
    places = [
        (c, group)
        for group in custom(n)
        if not keys(n, group)
        for c in (grid.components(n, t) for t in CATALOGUE if t not in NO_MEMBERS)
        if c.name != "Bus" and group in c.static
    ]
    own = {}
    for c, group in places:
        labels = c.static[group].fillna("")
        own[c.name, group] = labels[labels != inherited(c, group)]
    yield
    for c, group in places:
        if group not in custom(n):
            continue
        # A renamed component has a new name, but the column has moved with it.
        before = own[c.name, group]
        kept = before.index.intersection(c.static.index)
        labels = inherited(c, group)
        labels[kept] = c.static[group].fillna("")[kept]
        set_labels(c, group, labels)


def assign(
    n: pypsa.Network, group: str, chosen: dict[str, list[str]], label: str
) -> None:
    """Give components a label, or none with an empty text."""
    with following_buses(n):
        if "Bus" in chosen:
            c = grid.components(n, "Bus")
            old = (
                c.static[group] if group in c.static else pd.Series("", c.static.index)
            )
            labels = old.astype(object).fillna("")
            labels[labels.index.get_level_values("name").isin(chosen["Bus"])] = label
            c.static[group] = labels.astype(str)
    for type_, names in chosen.items():
        if type_ == "Bus":
            continue
        c = grid.components(n, type_)
        labels = resolved(c, group)
        labels[labels.index.get_level_values("name").isin(names)] = label
        set_labels(c, group, labels)


def set_labels(c: Any, group: str, labels: pd.Series) -> None:
    """Write a column only if it says more than the buses do."""
    if group in c.static:
        c.static = c.static.drop(columns=group)
    if not labels.equals(resolved(c, group)):
        c.static[group] = labels.astype(str)


def members(n: pypsa.Network, group: str) -> dict[str, list[Member]]:
    """The components of each label that has some.

    What connects several buses belongs to each of them, and so to each of their energy
    carriers. A link from gas to electricity is in both.
    """
    if group == "bus_carrier":
        energy = energy_carriers(n)
        by_carrier: dict[str, dict[Member, None]] = {}
        for bus, refs in members(n, "bus").items():
            if bus in energy.index:
                by_carrier.setdefault(str(energy[bus]), {}).update(dict.fromkeys(refs))
        return {label: list(refs) for label, refs in by_carrier.items()}
    # The inner one is a set that keeps the order.
    found: dict[str, dict[Member, None]] = {}
    for type_ in CATALOGUE:
        if type_ in NO_MEMBERS:
            continue
        if group != "bus":
            labels = belongs(n, type_, group)
            if group == "carrier" and len(labels):
                labels = labels[is_technology(n, type_, labels)]
            for name, label in labels.items():
                found.setdefault(str(label), {})[type_, str(name)] = None
            continue
        c = grid.components(n, type_)
        columns = ["name"] if type_ == "Bus" else grid.bus_columns(c)
        data = first_scenario(n, c.static).reset_index()
        for column in columns if len(data) else []:
            for name, bus in zip(data["name"], data[column], strict=True):
                if bus:
                    found.setdefault(bus, {})[type_, name] = None
    return {label: list(refs) for label, refs in found.items()}


def selected(n: pypsa.Network, group: str, label: str) -> list[Member]:
    """What selecting a label, or a composite, selects."""
    if group == COMPOSITE:
        return instances(n).get(label, ("", []))[1]
    if group not in BUILT_IN and group not in custom(n):
        return []
    return members(n, group).get(label, [])


def inside(
    n: pypsa.Network, group: str, label: str
) -> tuple[list[tuple[str, str]], list[Member]]:
    """The next level of the tree: labels of other groups, and what is in none."""
    refs = members(n, group).get(label, [])
    if group == "bus":
        return [], [ref for ref in refs if ref != ("Bus", label)]
    if group == "carrier":
        return [], refs
    if group == "bus_carrier":
        energy = energy_carriers(n)
        return [("bus", str(bus)) for bus in energy.index[energy == label]], []
    labels: list[tuple[str, str]] = []
    covered: set[Member] = set()
    for name in custom(n):
        rows = table(n, name)
        if name == group or group not in rows or keys(n, name):
            continue
        found = members(n, name)
        for child in rows.index[rows[group] == label]:
            labels.append((name, str(child)))
            covered.update(found.get(str(child), []))
    at_bus = members(n, "bus")
    for type_, bus in refs:
        if type_ == "Bus" and (type_, bus) not in covered:
            labels.append(("bus", bus))
            covered.update(at_bus[bus])
    return labels, [ref for ref in refs if ref not in covered]


def instances(n: pypsa.Network) -> dict[str, tuple[str, list[Member]]]:
    """The type and the components of each composite."""
    found: dict[str, tuple[str, list[Member]]] = {}
    for type_ in CATALOGUE:
        static = first_scenario(n, grid.components(n, type_).static)
        if "composite_type" not in static:
            continue
        rows = static[static.composite_type.fillna("") != ""]
        for name, instance, kind in zip(
            rows.index, rows[COMPOSITE], rows.composite_type, strict=True
        ):
            found.setdefault(instance, (kind, []))[1].append((type_, name))
    return found


def changes(old: pypsa.Network, new: pypsa.Network) -> list[str]:
    """What differs in groups and composites, in words."""
    found = []
    before, after = custom(old), custom(new)
    found += [f"Without the group {name}" for name in before if name not in after]
    for name in after:
        labels = table(new, name)
        if name not in before:
            found.append(f"New group {name} with {count(len(labels), 'label')}")
        elif not labels.equals(table(old, name)):
            found.append(f"Other labels in the group {name}")
        moved = sum(assigned(old, new, type_, name) for type_ in CATALOGUE)
        if moved:
            found.append(f"{count(moved, 'component')} in another {name}")
    types = set(new.composites), set(old.composites)
    found += [f"New composite type {name}" for name in sorted(types[0] - types[1])]
    found += [f"Without the composite type {t}" for t in sorted(types[1] - types[0])]
    for name in sorted(types[0] & types[1]):
        a, b = old.composites[name], new.composites[name]
        if a.definition != b.definition:
            found.append(f"Changed composite type {name}")
        elif parameters_differ(old, new, b.definition):
            found.append(f"Changed composites of the type {name}")
    return found


def parameters_differ(old: pypsa.Network, new: pypsa.Network, definition: Any) -> bool:
    """Compare what only the math of a composite reads. The rest is in its parts."""
    type_ = next(t for t, parts in definition["components"].items() if parts)
    a, b = old.c[type_].static, new.c[type_].static
    both = a.index.intersection(b.index)
    prefix = f"{definition['name']}_"
    columns = [c for c in b.columns if c.startswith(prefix) and c in a]
    return not a.loc[both, columns].equals(b.loc[both, columns])


def assigned(old: pypsa.Network, new: pypsa.Network, type_: str, group: str) -> int:
    """How many components that both networks have were given another label."""

    def own(n: pypsa.Network) -> pd.Series:
        static = first_scenario(n, grid.components(n, type_).static)
        empty = pd.Series("", index=static.index)
        return static[group].fillna("") if group in static else empty

    a, b = own(old), own(new)
    both = a.index.intersection(b.index)
    return int((a[both] != b[both]).sum())


def count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"
