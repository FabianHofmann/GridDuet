"""Read the groups and composites of a network, which PyPSA has from version 2 on.

A group is a table of labels, such as countries. A column with its name says to which
label a component belongs. Without one, a component belongs to the label of its bus.
Buses and carriers are groups too. A composite is a set of components that model one
technology.
"""

from typing import Any

import pandas as pd
import pypsa
from pypsa._resolve import resolve
from pypsa.components.groups import Group

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import CATALOGUE
from pypsa_gui.core.grid import ActionError

BUILT_IN = {"bus": "Bus", "carrier": "Carrier"}
"""The groups that are component types as well, by the name of their column."""
NO_MEMBERS = {"Carrier", "GlobalConstraint"}
COMPOSITE = "composite"
"""The column with the composite that a component is part of."""

Member = tuple[str, str]
"""Type and name of a component."""


def custom(n: pypsa.Network) -> list[str]:
    """The names of the groups that the user has added."""
    return [group.name for group in n.groups if isinstance(group, Group)]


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
    if group in BUILT_IN:
        return grid.names(n, BUILT_IN[group])
    return table(n, group).index


def belongs(n: pypsa.Network, type_: str, group: str) -> pd.Series:
    """The label of each component of a type, without those that have none.

    This is the rule of PyPSA's statistics. A branch belongs to a label if both of its
    ends do.
    """
    c = grid.components(n, type_)
    if c.static.empty:
        return pd.Series(dtype=object)
    try:
        found = resolve(c, group)
    except KeyError:
        columns = grid.bus_columns(c)
        found = resolve(c, group, columns[0].removeprefix("bus"))
        for column in columns[1:]:
            other = resolve(c, group, column.removeprefix("bus"))
            # Links and processes may leave further buses empty.
            found = found.where((found == other) | (c.static[column] == ""))
    found = first_scenario(n, found).dropna()
    return found[found != ""]


def members(n: pypsa.Network, group: str) -> dict[str, list[Member]]:
    """The components of each label that has some."""
    found: dict[str, list[Member]] = {}
    if group == "bus":
        for type_ in CATALOGUE:
            if type_ in NO_MEMBERS:
                continue
            c = grid.components(n, type_)
            columns = ["name"] if type_ == "Bus" else grid.bus_columns(c)
            data = first_scenario(n, c.static).reset_index()
            for column in columns if len(data) else []:
                for name, bus in zip(data["name"], data[column], strict=True):
                    ref = (type_, name)
                    if bus and ref not in found.setdefault(bus, []):
                        found[bus].append(ref)
        return found
    for type_ in CATALOGUE:
        if type_ in NO_MEMBERS:
            continue
        for name, label in belongs(n, type_, group).items():
            found.setdefault(str(label), []).append((type_, str(name)))
    return found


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
        elif any(
            not first_scenario(old, old.c[c].static)
            .filter(like=f"{name}_")
            .equals(first_scenario(new, new.c[c].static).filter(like=f"{name}_"))
            for c in list(b.definition["components"])[:1]
        ):
            found.append(f"Changed composites of the type {name}")
    return found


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
