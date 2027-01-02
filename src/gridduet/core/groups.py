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

from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from typing import Any

import pandas as pd
import pypsa
from pypsa._resolve import resolve
from pypsa.components.groups import Group

from gridduet.core import grid
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.grid import ActionError

BUILT_IN = {"bus_carrier": "Carrier", "bus": "Bus", "carrier": "Carrier"}
"""The groups whose labels are components as well, by their name in the statistics."""
FOLLOWS_BUS = {"Load", "Line", "Transformer"}
"""Types that often have the carrier of their bus, which is no technology then."""
NO_MEMBERS = {"Carrier", "GlobalConstraint"}
COMPOSITE = "composite"
"""The column with the composite that a component is part of."""
KIND = "composite_type"
"""The column with the type of that composite. As a group, it has all of a type."""
COMPOSITE_TYPE = "Composite"
"""Stands for a composite as one element where results are chosen."""
TAGS = (COMPOSITE, KIND, "composite_member")
"""The columns with which PyPSA marks the parts of composites."""

Member = tuple[str, str]
"""Type and name of a component."""


def outside_composites(table: pd.DataFrame) -> pd.DataFrame:
    """Without the parts of composites, whose values come from their parameters."""
    if KIND not in table:
        return table
    return table[table[KIND].fillna("") == ""]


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


def exists(n: pypsa.Network, group: str) -> bool:
    """Whether something can be selected by the labels of this group."""
    return group in {COMPOSITE, KIND, *BUILT_IN} or group in custom(n)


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
    if group == COMPOSITE:
        return pd.Index(list(instances(n)), dtype=object)
    if group == KIND:
        return pd.Index(list(n.composites), dtype=object)
    if group == "bus":
        return grid.names(n, "Bus")
    if group in BUILT_IN:
        known = grid.names(n, "Carrier")
        energy = energy_carriers(n).unique()
        if group == "bus_carrier":
            used, unused = list(energy), known[:0]
        else:
            used = [name for t in CATALOGUE for name in technologies(n, t).unique()]
            # One that nothing uses yet is here, so that each carrier is somewhere.
            unused = known[~known.isin([*energy, *used])]
        # Components can have a carrier that is not in the table.
        missing = [name for name in dict.fromkeys(used) if name not in known]
        listed = known[known.isin(used) | known.isin(unused)]
        return listed.append(pd.Index(missing, dtype=object))
    return table(n, group).index


def energy_carriers(n: pypsa.Network) -> pd.Series:
    """The carrier of each bus that has one."""
    found = first_scenario(n, grid.components(n, "Bus").static).carrier
    return found[found.fillna("") != ""].astype(object)


def technologies(n: pypsa.Network, type_: str) -> pd.Series:
    """The carrier of each component where it says more than that of its bus."""
    static = first_scenario(n, grid.components(n, type_).static)
    if type_ in {"Bus", *NO_MEMBERS} or "carrier" not in static or static.empty:
        return pd.Series(dtype=object)
    found = static.carrier[static.carrier.fillna("") != ""].astype(object)
    if type_ not in FOLLOWS_BUS:
        return found
    bus = static["bus" if "bus" in static else "bus0"].reindex(found.index)
    return found[found != bus.map(energy_carriers(n))]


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
        if not columns:
            return pd.Series("", index=c.static.index, dtype=object)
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
    label of their bus there, which has to change with it. The same holds for a bus and
    the label that its country has, if the group contains countries.

    The buses of composites also stay beside the bus that they are connected to.
    """
    places = [
        (c, group)
        for group in custom(n)
        if not keys(n, group)
        for c in (grid.components(n, t) for t in CATALOGUE if t not in NO_MEMBERS)
        if group in c.static
    ]
    own = {}
    for c, group in places:
        labels = c.static[group].fillna("")
        # Without a clear way to the group, as in a cycle, each keeps what it has.
        with suppress(ValueError):
            own[c.name, group] = labels, labels != inherited(c, group)
    with following_homes(n):
        yield
    for c, group in places:
        if group not in custom(n) or (c.name, group) not in own:
            continue
        # A renamed component has a new name, but the column has moved with it.
        before, is_own = own[c.name, group]
        now = c.static[group].fillna("")
        both = before.index.intersection(now.index)
        # What was given a label meanwhile keeps that one.
        kept = both[is_own[both] | (before[both] != now[both])]
        try:
            labels = inherited(c, group)
        except ValueError:
            continue
        labels[kept] = now[kept]
        set_labels(c, group, labels)


def assign(
    n: pypsa.Network, group: str, chosen: dict[str, list[str]], label: str
) -> None:
    """Give components a label, or none with an empty text."""
    with following_buses(n):
        if "Bus" in chosen:
            c = grid.components(n, "Bus")
            labels = resolved(c, group)
            labels[labels.index.get_level_values("name").isin(chosen["Bus"])] = label
            set_labels(c, group, labels)
    for type_, names in chosen.items():
        if type_ == "Bus":
            continue
        c = grid.components(n, type_)
        labels = resolved(c, group)
        labels[labels.index.get_level_values("name").isin(names)] = label
        set_labels(c, group, labels)


def place_buses(n: pypsa.Network, column: str, labels: dict[str, str]) -> None:
    """Give each of these buses its label in a column or an added group."""
    c = grid.components(n, "Bus")
    if column not in custom(n):
        names = c.static.index.get_level_values("name")
        old = c.static.get(column, pd.Series("", index=c.static.index))
        given = pd.Series(names.map(labels), index=c.static.index, dtype=object)
        c.static[column] = given.where(given.notna(), old).fillna("").astype(str)
        return
    known = labels_of(n, column)
    given_labels = filter(None, dict.fromkeys(labels.values()))
    new = [label for label in given_labels if label not in known]
    with following_buses(n):
        if new:
            n.groups[column].add(new)
        found = resolved(c, column)
        given = pd.Series(
            found.index.get_level_values("name").map(labels), found.index, dtype=object
        )
        set_labels(c, column, given.where(given.notna(), found))


def set_labels(c: Any, group: str, labels: pd.Series) -> None:
    """Write a column only if it says more than the other tables do."""
    is_kept = c.name == "Bus" and group in c.static and not labels.any()
    if group in c.static:
        c.static = c.static.drop(columns=group)
    if not labels.equals(resolved(c, group)) or is_kept:
        c.static[group] = labels.astype(str)


def members(n: pypsa.Network, group: str) -> dict[str, list[Member]]:
    """The components of each label that has some.

    What connects several buses belongs to each of them, and so to each of their energy
    carriers. A link from gas to electricity is in both.
    """
    if group == COMPOSITE:
        return {name: parts for name, (_, parts) in instances(n).items()}
    if group == KIND:
        by_kind: dict[str, list[Member]] = {}
        for kind, parts in instances(n).values():
            by_kind.setdefault(kind, []).extend(parts)
        return by_kind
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
            is_technology = group == "carrier"
            labels = (
                technologies(n, type_) if is_technology else belongs(n, type_, group)
            )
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


Members = dict[str, list[Member]]


def below(n: pypsa.Network, group: str) -> list[tuple[str, str, str]]:
    """Labels of other added groups in this one: its label, the group and the label."""
    if group not in custom(n):
        return []
    return [
        (str(parent), name, str(child))
        for name in custom(n)
        if name != group and not keys(n, name) and group in (rows := table(n, name))
        for child, parent in rows[group].items()
        if parent
    ]


def inside(
    n: pypsa.Network, group: str, label: str, members: Callable[[str], Members]
) -> tuple[list[tuple[str, str]], list[Member]]:
    """The next level of the tree: labels of other groups, and what is in none."""
    refs = members(group).get(label, [])
    if group == "bus":
        return [], [ref for ref in refs if ref != ("Bus", label)]
    if group in {"carrier", COMPOSITE}:
        return [], refs
    if group == KIND:
        return [(COMPOSITE, name) for name in of_kind(n, label)], []
    if group == "bus_carrier":
        energy = energy_carriers(n)
        return [("bus", str(bus)) for bus in energy.index[energy == label]], []
    labels: list[tuple[str, str]] = []
    covered: set[Member] = set()
    for parent, name, child in below(n, group):
        if parent == label:
            labels.append((name, child))
            covered.update(members(name).get(child, []))
    at_bus = members("bus")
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


def of_kind(n: pypsa.Network, *kinds: str) -> list[str]:
    """The composites of some types."""
    return [name for name, (kind, _) in instances(n).items() if kind in kinds]


def require_label(n: pypsa.Network, group: str, *names: str) -> None:
    if not exists(n, group):
        require(n, group)
    known = set(labels_of(n, group))
    for name in names:
        if name in known:
            continue
        if group == COMPOSITE:
            raise ActionError(f"There is no composite '{name}'.")
        if group == KIND:
            raise ActionError(f"There is no composite type '{name}'.")
        raise ActionError(f"The group '{group}' has no label '{name}'.")


def require_composite(n: pypsa.Network, name: str) -> None:
    if name not in instances(n):
        raise ActionError(f"There is no composite '{name}'.")


Place = tuple[float, float]


def places_of_buses(n: pypsa.Network) -> dict[str, Place]:
    table = first_scenario(n, grid.components(n, "Bus").static)[["x", "y"]].fillna(0)
    return dict(zip(table.index, zip(table.x, table.y, strict=True), strict=True))


def homes(n: pypsa.Network) -> dict[str, Place]:
    """Where the bus is that a composite is connected to, for each bus of a composite.

    That is the first one outside of it that has coordinates.
    """
    inner: dict[str, list[str]] = {}
    outer: dict[str, dict[str, None]] = {}
    for type_ in CATALOGUE:
        c = grid.components(n, type_)
        if "composite_type" not in c.static:
            continue
        static = first_scenario(n, c.static)
        rows = static[static.composite_type.fillna("") != ""]
        if type_ == "Bus":
            for name, instance in rows[COMPOSITE].items():
                inner.setdefault(instance, []).append(str(name))
            continue
        ends = [rows[column] for column in grid.bus_columns(c)]
        for instance, *buses in zip(rows[COMPOSITE], *ends, strict=True):
            outer.setdefault(instance, {}).update(dict.fromkeys(buses))
    if not inner:
        return {}
    known = places_of_buses(n)
    found = {}
    for instance, own in inner.items():
        others = [bus for bus in outer.get(instance, {}) if bus not in own]
        home = next((known[bus] for bus in others if any(known.get(bus, ()))), None)
        if home is not None:
            found.update(dict.fromkeys(own, home))
    return found


@contextmanager
def following_homes(n: pypsa.Network) -> Iterator[None]:
    """Keep the buses of composites where the composites are while the network changes.

    Without coordinates, a map would draw them far away. Those that have a place of
    their own stay there.
    """
    before, old = homes(n), places_of_buses(n)
    yield
    after = homes(n)
    if after == before:
        return
    now = places_of_buses(n)
    moving = {
        bus: home
        for bus, home in after.items()
        if home != before.get(bus)
        and (not any(now[bus]) or now[bus] == old.get(bus) == before.get(bus))
    }
    if not moving:
        return
    static = grid.components(n, "Bus").static
    names = static.index.get_level_values("name")
    rows = names.isin(list(moving))
    static.loc[rows, ["x", "y"]] = [moving[bus] for bus in names[rows]]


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
    for column in text_columns(new, "Bus"):
        moved = 0 if column in after else assigned(old, new, "Bus", column)
        if moved:
            found.append(f"{moved} bus{'es' * (moved > 1)} with another {column}")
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


def text_columns(n: pypsa.Network, type_: str) -> list[str]:
    """Columns with text that somebody has added, without those of composites."""
    c = grid.components(n, type_)
    prefixes = tuple(f"{name}_" for name in n.composites)
    return [
        str(column)
        for column in c.static.columns.difference(c.defaults.index, sort=False)
        if column not in TAGS
        and not str(column).startswith(prefixes)
        and (
            pd.api.types.is_string_dtype(c.static[column])
            or c.static[column].dtype == object
        )
    ]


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
