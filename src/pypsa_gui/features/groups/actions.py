"""Divide the components into groups, such as countries, and select them."""

import math
import re
from typing import Annotated, Any, NotRequired, TypedDict

import pandas as pd
from pydantic import Field
from pypsa.components.groups import _check_name
from pypsa.components.types import component_types_df

from pypsa_gui.core import grid, groups
from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import ActionError, Json, Value
from pypsa_gui.core.refs import Ref
from pypsa_gui.core.refs import label as label_of
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Selected, Session
from pypsa_gui.features.groups.composites import (
    EXAMPLE,
    CompositeTypeInfo,
    composite_types,
)

GroupName = Annotated[
    str,
    Field(
        description="`bus_carrier` for energy carriers, `carrier` for technologies, "
        "`bus`, or the name of an added group"
    ),
]


class Label(TypedDict):
    name: str
    values: dict[str, Value]
    """Only for an added group. Carriers and buses are components, which have more."""
    members: int
    """How many components belong to it."""
    has_inside: bool
    """Whether it opens to a next level."""
    unit: NotRequired[str]
    """Of the buses, if it is not MW and they all have the same."""


class GroupInfo(TypedDict):
    name: str
    type: ComponentType | None
    """Set for a group that is a component type as well."""
    keys: list[str]
    """Other groups that together name a row, such as country and carrier."""
    columns: list[str]
    total: int
    labels: list[Label]
    problem: str | None
    """Why PyPSA cannot tell what belongs to it."""


class Column(TypedDict):
    """A column of components that could become a group."""

    name: str
    types: list[ComponentType]
    labels: int


class Branch(TypedDict):
    """A label below another one."""

    group: str
    name: str
    members: int
    has_inside: bool
    color: str


class Inside(TypedDict):
    """The next level below a label."""

    labels: list[Branch]
    """Such as the buses of an energy carrier, or the countries of a bidding zone."""
    components: list[Selected]
    """What belongs to it, but to none of these labels."""
    total_labels: int
    total_components: int


class Groups(TypedDict):
    groups: list[GroupInfo]
    inside: NotRequired[Inside]
    """Only if a label is given."""
    possible: list[Column]
    composite_types: list[CompositeTypeInfo]
    composite_example: str
    """A definition to start from, for define_composite. Empty if a label is given."""


class GroupSelection(TypedDict):
    selection: list[Selected]
    note: NotRequired[str]


@action()
def get_groups(
    s: Session,
    group: Annotated[GroupName | None, Field(description="By default all")] = None,
    limit: Annotated[
        int,
        Field(
            ge=1,
            description="Labels per group, composites per type, or entries inside a "
            "label",
        ),
    ] = 100,
    label: Annotated[
        str | None, Field(description="Get what is inside this label of the group")
    ] = None,
) -> Groups:
    """Get groups of components, such as energy carriers or countries, and their labels.

    They form a tree: with a `label`, `inside` has the next level. An energy carrier has
    buses, a bus has what is attached to it, and an added group can be inside another.

    Also returns the composite types: technologies made of several components, such as a
    battery with a charger, a discharger and a store. Each has its parts, its math and
    its composites. `composite_example` is a definition to start a new type from.

    `possible` lists columns that could become a group with edit_group.
    """
    n = s.inputs
    names = [*groups.BUILT_IN, *groups.custom(n)]
    if group is not None and group not in names:
        raise ActionError(f"There is no group '{group}'. There are {names}.")
    if label is not None:
        if group is None:
            raise ActionError("Give the group of the label.")
        require_label(n, group, label)
        return {
            "groups": [],
            "inside": inside(s, group, label, limit),
            "possible": [],
            "composite_types": [],
            "composite_example": "",
        }
    return {
        "groups": [read(s, name, limit) for name in names if group in {None, name}],
        "possible": possible(n),
        "composite_types": composite_types(n, limit),
        "composite_example": EXAMPLE,
    }


def opens(s: Session, group: str) -> set[str]:
    """The labels of a group that have a next level."""
    if group == "bus":
        # The bus itself is not a level below it.
        return {name for name, found in s.members(group).items() if len(found) > 1}
    return {
        *s.members(group),
        *(parent for parent, *_ in groups.below(s.inputs, group)),
    }


def inside(s: Session, group: str, label: str, limit: int) -> Inside:
    n = s.inputs
    try:
        labels, components = groups.inside(n, group, label, s.members)
        members = {name: s.members(name) for name in dict(labels)}
        opening = {name: opens(s, name) for name in members}
    except ValueError as error:
        raise ActionError(str(error)) from error
    colors = {
        name: groups.table(n, name).get("color")
        for name in members
        if name not in groups.BUILT_IN
    }

    def color(name: str, child: str) -> str:
        column = colors.get(name)
        value = None if column is None else column[child]
        return value if isinstance(value, str) else ""

    return {
        "labels": [
            {
                "group": name,
                "name": child,
                "members": len(members[name].get(child, [])),
                "has_inside": child in opening[name],
                "color": color(name, child),
            }
            for name, child in labels[:limit]
        ],
        "components": [{"type": t, "name": name} for t, name in components[:limit]],
        "total_labels": len(labels),
        "total_components": len(components),
    }


def units(n: Any, group: str) -> dict[str, str]:
    """The unit of each energy carrier or bus, if it is given and the same."""
    if group not in {"bus", "bus_carrier"}:
        return {}
    buses = groups.first_scenario(n, grid.components(n, "Bus").static)
    if buses.empty:
        return {}
    given = buses.unit.astype(object).where(buses.unit.notna(), "").replace("None", "")
    by = buses.index if group == "bus" else buses.carrier
    return {
        str(label): str(found.iloc[0])
        for label, found in given.groupby(by.to_numpy())
        if found.iloc[0] and found.nunique() == 1
    }


def read(s: Session, group: str, limit: int) -> GroupInfo:
    n = s.inputs
    is_custom = group not in groups.BUILT_IN
    labels = groups.labels_of(n, group)
    data = groups.table(n, group) if is_custom else pd.DataFrame(index=labels)
    members, problem, unit = {}, None, units(n, group)
    opening = {parent for parent, *_ in groups.below(n, group)}
    try:
        members = s.members(group)
        opening = opens(s, group)
    except ValueError as error:
        problem = str(error)

    def built_in(name: str) -> Label:
        label: Label = {
            "name": name,
            "values": {},
            "members": len(members.get(name, [])),
            "has_inside": name in opening,
        }
        if name in unit:
            label["unit"] = unit[name]
        return label

    return {
        "name": group,
        "type": groups.BUILT_IN.get(group),
        "keys": groups.keys(n, group) if is_custom else [],
        "columns": [str(column) for column in data.columns],
        "total": len(labels),
        "labels": [
            {
                "name": str(name),
                "values": {str(k): grid.to_json(v) for k, v in row.items()},
                "members": len(members.get(str(name), [])),
                "has_inside": str(name) in opening,
            }
            for name, row in zip(
                labels[:limit], data.head(limit).to_dict("records"), strict=True
            )
        ]
        if is_custom
        else [built_in(str(name)) for name in labels[:limit]],
        "problem": problem,
    }


def possible(n: Any) -> list[Column]:
    """Columns with text that PyPSA does not know, so somebody added them."""
    taken = {
        *groups.BUILT_IN,
        *groups.custom(n),
        groups.COMPOSITE,
        "composite_type",
        "composite_member",
    }
    own = tuple(f"{name}_" for name in n.composites)
    found: dict[str, Column] = {}
    values: dict[str, set[str]] = {}
    for type_ in CATALOGUE:
        c = grid.components(n, type_)
        for column in c.static.columns.difference(c.defaults.index, sort=False):
            text = c.static[column]
            is_text = pd.api.types.is_string_dtype(text) or text.dtype == object
            if column in taken or not is_text or (own and column.startswith(own)):
                continue
            try:
                _check_name(str(column), groups.custom(n))
            except ValueError:
                continue
            used = {str(value) for value in text.dropna().unique() if value != ""}
            if not used:
                continue
            entry = found.setdefault(column, {"name": column, "types": [], "labels": 0})
            entry["types"].append(type_)
            values.setdefault(column, set()).update(used)
            entry["labels"] = len(values[column])
    return list(found.values())


@action(
    summary=lambda s, group, label, add=False: (
        f"Select everything in the {group} '{label}'"
    )
)
def select_group(
    s: Session,
    group: Annotated[
        str,
        Field(
            description="`bus_carrier` for an energy carrier with its buses and all "
            "at them, `carrier` for a technology, `bus` for all at a bus, an added "
            "group, or `composite` for all parts of one composite"
        ),
    ],
    label: Annotated[str, Field(description="For example the name of a carrier")],
    add: Annotated[
        bool, Field(description="Keep what is selected, and add to it")
    ] = False,
) -> GroupSelection:
    """Select all components of a group, which the human sees in every view."""
    if group == groups.COMPOSITE:
        known = groups.instances(s.network)
        if label not in known:
            raise ActionError(f"There is no composite '{label}'.")
    else:
        require_label(s.network, group, label)
    found = groups.selected(s.network, group, label)
    selection: list[Selected] = [{"type": t, "name": name} for t, name in found]
    if add:
        known_refs = {(ref["type"], ref["name"]) for ref in s.selection}
        new = [r for r in selection if (r["type"], r["name"]) not in known_refs]
        s.selection = [*s.selection, *new]
        s.selected_group = None
    else:
        s.selection = selection
        s.selected_group = {"group": group, "label": label}
    result: GroupSelection = {"selection": s.selection}
    if not found:
        result["note"] = f"Nothing belongs to the {group} '{label}'."
    return result


def require_label(n: Any, group: str, name: str) -> None:
    if group not in groups.BUILT_IN:
        groups.require(n, group)
    if name not in groups.labels_of(n, group):
        raise ActionError(f"The group '{group}' has no label '{name}'.")


Rows = dict[str, dict[str, Any]]


@action(
    summary=lambda s, name, **_: (
        f"{'Edit' if name in groups.custom(s.network) else 'Add'} the group '{name}'"
    ),
    edits_network=True,
)
def edit_group(
    s: Session,
    name: Annotated[
        str, Field(description="Lower case and singular, for example `country`")
    ],
    labels: Annotated[
        Rows | None,
        Field(
            description="Labels to add or change, each with its values, such as "
            '{"DE": {"nice_name": "Germany", "color": "#2ca02c"}}. Any column is '
            "possible; charts use these two. For a new group, the default is what "
            "components have in the column `name`, such as the countries of the buses"
        ),
    ] = None,
    rename: Annotated[
        dict[str, str] | None, Field(description="New names of labels, by the old ones")
    ] = None,
    remove: Annotated[
        list[str] | None, Field(description="Their components then have no label")
    ] = None,
    keys: Annotated[
        list[str] | None,
        Field(
            description="Only for a new group: groups that together name a row, for a "
            "table such as one row per country and carrier. Each label gives them as "
            "values"
        ),
    ] = None,
) -> Json:
    """Add a group, such as countries or operators, or change its labels.

    Put components into it with assign_group. What is at a bus belongs to the same
    label as the bus, so it is mostly enough to assign the buses. Statistics can use it.
    """
    n = s.network
    if name in groups.BUILT_IN:
        raise ActionError(f"'{name}' consists of components. Use update_components.")
    if name not in groups.custom(n):
        if remove or rename:
            groups.require(n, name)
        if labels is None:
            labels = {value: {} for value in used_labels(n, name)}
        try:
            n.groups.add(name, keys=keys)
        except (ValueError, TypeError) as error:
            raise ActionError(str(error)) from error
    elif keys is not None and groups.keys(n, name) != keys:
        raise ActionError("The keys of a group cannot change. Remove it first.")
    for old in [*(remove or []), *(rename or {})]:
        require_label(n, name, old)
    if remove:
        others = [n.groups[g] for g in groups.custom(n) if name in n.groups[g].static]
        for other in others:
            used = other.static[name].isin(remove).any()
            if used and name in groups.keys(n, other.name):
                raise ActionError(f"The group '{other.name}' needs these labels.")
        n.groups[name].remove(remove)
        for table in [*(grid.components(n, t) for t in CATALOGUE), *others]:
            if name in table.static:
                table.static.loc[table.static[name].isin(remove), name] = ""
    if rename:
        if any(not new.strip() for new in rename.values()):
            raise ActionError("A label needs a name.")
        try:
            n.groups[name].rename_component_names(**rename)
        except ValueError as error:
            raise ActionError(str(error)) from error
    with groups.following_buses(n):
        write(n, name, labels or {})
    return {"group": name, "labels": [str(x) for x in groups.table(n, name).index]}


def used_labels(n: Any, column: str) -> list[str]:
    found: dict[str, None] = {}
    if column in component_types_df.list_name.to_numpy():
        return []
    for type_ in CATALOGUE:
        c = grid.components(n, type_)
        if column in c.static and column not in c.defaults.index:
            values = c.static[column].dropna().unique()
            found.update(dict.fromkeys(str(v) for v in values if v != ""))
    return sorted(found)


def write(n: Any, group: str, labels: dict[str, dict[str, Any]]) -> None:
    """Add labels, or change the given values of those that exist, in all scenarios."""
    if any(not name.strip() for name in labels):
        raise ActionError("A label needs a name.")
    target, keys = n.groups[group], groups.keys(n, group)
    known = groups.labels_of(n, group)
    pointers = {*groups.BUILT_IN, *groups.custom(n), *keys}
    new = [name for name in labels if name not in known]
    try:
        if new:
            columns = {
                key: [as_text(labels[name].get(key)) for name in new] for key in keys
            }
            target.add(new, **columns)
        rows = target.static.index.get_level_values("name")
        for column in dict.fromkeys(c for given in labels.values() for c in given):
            check_column(column)
            old = target.static.get(column, pd.Series("", index=target.static.index))
            values = old.astype(object).where(old.notna(), "")
            is_text = (
                column in pointers
                or values.map(
                    lambda value: isinstance(value, str) and value != ""
                ).any()
            )
            for name, given in labels.items():
                if column in given:
                    value = given[column]
                    values[rows == name] = (
                        as_text(value) if is_text else as_value(value)
                    )
            target.static[column] = as_column(values)
            is_pointer = column in groups.custom(n) and column not in keys
            if is_pointer and not values.astype(bool).any():
                # Even an empty one would put this group into the other.
                target.static = target.static.drop(columns=column)
        target._check_key_cells()
    except (ValueError, TypeError) as error:
        raise ActionError(str(error)) from error


def check_column(column: str) -> None:
    if (
        not column.strip()
        or column in {"i", "name"}
        or column.startswith(("t_", "pw_"))
    ):
        raise ActionError(f"A column cannot have the name '{column}'.")


def as_text(value: Any) -> str:
    return "" if value is None else str(value)


NUMBER = re.compile(r"-?(0|[1-9]\d*)(\.\d+)?(e[+-]?\d+)?", re.IGNORECASE)


def as_value(value: Any) -> Any:
    """What a text from the form stands for. A code such as 049 stays a text."""
    if value is None:
        return ""
    if isinstance(value, str):
        if NUMBER.fullmatch(value):
            return float(value)
        return {"True": True, "False": False}.get(value, value)
    if isinstance(value, bool | int | float):
        return value
    raise ActionError(f"A label cannot have the value {value!r}.")


def as_column(values: pd.Series) -> pd.Series:
    """Numbers or yes and no if all are, or else text."""
    given = values[values.map(lambda value: value != "")]
    is_bool = given.map(lambda value: isinstance(value, bool))
    if len(given) and is_bool.all() and len(given) == len(values):
        return values.astype(bool)
    is_number = given.map(lambda value: isinstance(value, int | float))
    if len(given) and is_number.all() and not is_bool.any():
        return values.where(values != "", math.nan).astype(float)
    return values.map(str).astype(str)


@action(summary=lambda s, name: f"Remove '{name}'", edits_network=True)
def remove_group(s: Session, name: str) -> Json:
    """Remove an added group, or a composite type that has no composites.

    The components of a group stay, with their label as a plain value.
    """
    n = s.network
    try:
        if name in n.composites:
            n.composites.unregister(name)
        else:
            groups.require(n, name)
            n.groups.remove(name)
    except ValueError as error:
        raise ActionError(str(error)) from error
    return {"removed": name}


@action(
    summary=lambda s, group, components, label=None: (
        f"Put {label_of(components)} into the {group} '{label}'"
        if label
        else f"Take {label_of(components)} out of the group '{group}'"
    ),
    edits_network=True,
)
def assign_group(
    s: Session,
    group: Annotated[
        str, Field(description="`carrier`, or the name of an added group")
    ],
    components: Annotated[list[Ref], Field(min_length=1)],
    label: Annotated[
        str | None,
        Field(description="Where they belong then, or null to take them out"),
    ] = None,
) -> Json:
    """Put components into a group, such as buses into a country.

    What is at a bus follows the bus, unless it has a label of its own.
    """
    n = s.network
    if group in {"bus", "bus_carrier"}:
        attribute = "bus" if group == "bus" else "carrier"
        raise ActionError(f"Change the attribute `{attribute}` with update_components.")
    if group == "carrier":
        if label is not None:
            grid.require(n, "Carrier", label)
    elif label is not None:
        require_label(n, group, label)
    else:
        groups.require(n, group)
    if group != "carrier" and (keys := groups.keys(n, group)):
        raise ActionError(
            f"Components find their row of '{group}' by {' and '.join(keys)}."
        )
    by_type: dict[str, list[str]] = {}
    for c in components:
        grid.require(n, c.type, c.name)
        if c.type in groups.NO_MEMBERS:
            raise ActionError(f"A {c.type} cannot be in a group.")
        by_type.setdefault(c.type, []).append(c.name)
    for type_, chosen in by_type.items():
        if group == "carrier":
            if "carrier" not in grid.inputs(n, type_).index:
                raise ActionError(f"A {type_} has no carrier.")
            values = {name: {"carrier": label or ""} for name in chosen}
            grid.set_values(n, type_, values)
    if group != "carrier":
        groups.assign(n, group, by_type, label or "")
    return {"assigned": len(components), "group": group, "label": label}
