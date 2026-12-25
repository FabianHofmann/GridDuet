"""Divide the components into groups, such as countries, and select them."""

from typing import Annotated, Any, NotRequired, TypedDict

import pandas as pd
from pydantic import Field
from pypsa.components.types import component_types_df

from pypsa_gui.core import grid, groups
from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import ActionError, Json, Value
from pypsa_gui.core.refs import Ref
from pypsa_gui.core.refs import label as label_of
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Selected, Session
from pypsa_gui.features.groups.composites import CompositeTypeInfo, composite_types

GroupName = Annotated[
    str, Field(description="`bus`, `carrier`, or the name of an added group")
]


class Label(TypedDict):
    name: str
    values: dict[str, Value]
    """Only for an added group. Carriers and buses are components, which have more."""
    members: int
    """How many components belong to it."""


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


class Groups(TypedDict):
    groups: list[GroupInfo]
    possible: list[Column]
    composite_types: list[CompositeTypeInfo]


class GroupSelection(TypedDict):
    selection: list[Selected]
    note: NotRequired[str]


@action()
def get_groups(
    s: Session,
    group: Annotated[GroupName | None, Field(description="By default all")] = None,
    limit: Annotated[int, Field(ge=1, description="Labels per group")] = 100,
) -> Groups:
    """Get groups of components, such as carriers or countries, with their labels.

    Also returns the composite types: technologies made of several components, such as a
    battery with a charger, a discharger and a store.

    `possible` lists columns that could become a group with edit_group.
    """
    n = s.inputs
    names = [*groups.BUILT_IN, *groups.custom(n)]
    if group is not None and group not in names:
        raise ActionError(f"There is no group '{group}'. There are {names}.")
    return {
        "groups": [read(n, name, limit) for name in names if group in {None, name}],
        "possible": possible(n),
        "composite_types": composite_types(n),
    }


def read(n: Any, group: str, limit: int) -> GroupInfo:
    is_custom = group not in groups.BUILT_IN
    labels = groups.labels_of(n, group)
    data = groups.table(n, group) if is_custom else pd.DataFrame(index=labels)
    members, problem = {}, None
    try:
        members = groups.members(n, group)
    except ValueError as error:
        problem = str(error)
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
            }
            for name, row in zip(
                labels[:limit], data.head(limit).to_dict("records"), strict=True
            )
        ]
        if is_custom
        else [
            {
                "name": str(name),
                "values": {},
                "members": len(members.get(str(name), [])),
            }
            for name in labels[:limit]
        ],
        "problem": problem,
    }


def possible(n: Any) -> list[Column]:
    """Columns with text that PyPSA does not know, so somebody added them."""
    taken = {*groups.custom(n), groups.COMPOSITE, "composite_type", "composite_member"}
    math = tuple(f"{name}_" for name in n.composites)
    found: dict[str, Column] = {}
    values: dict[str, set[str]] = {}
    for type_ in CATALOGUE:
        c = grid.components(n, type_)
        for column in c.static.columns.difference(c.defaults.index, sort=False):
            text = c.static[column]
            is_text = pd.api.types.is_string_dtype(text) or text.dtype == object
            if column in taken or not is_text or (math and column.startswith(math)):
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
            description="`bus`, `carrier`, an added group, or `composite` for all "
            "parts of one composite"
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
        found = known[label][1]
    else:
        require_label(s, group, label)
        found = groups.members(s.network, group).get(label, [])
    selection: list[Selected] = [{"type": t, "name": name} for t, name in found]
    if add:
        known_refs = {(ref["type"], ref["name"]) for ref in s.selection}
        new = [r for r in selection if (r["type"], r["name"]) not in known_refs]
        s.selection = [*s.selection, *new]
    else:
        s.selection = selection
        chosen = [ref.copy() for ref in selection]
        s.chosen_group = ({"group": group, "label": label}, chosen)
    result: GroupSelection = {"selection": s.selection}
    if not found:
        result["note"] = f"Nothing belongs to the {group} '{label}'."
    return result


def require_label(s: Session, group: str, name: str) -> None:
    if group not in groups.BUILT_IN:
        groups.require(s.network, group)
    if name not in groups.labels_of(s.network, group):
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
        raise ActionError(f"A {name} is a component. Use update_components.")
    if name not in groups.custom(n):
        if remove or rename:
            groups.require(n, name)
        if labels is None:
            labels = {value: {} for value in used_labels(n, name)}
        columns = {key: [row.get(key) for row in labels.values()] for key in keys or []}
        try:
            n.groups.add(name, list(labels) or None, keys=keys, **columns)
        except (ValueError, TypeError) as error:
            raise ActionError(str(error)) from error
    elif keys is not None and groups.keys(n, name) != keys:
        raise ActionError("The keys of a group cannot change. Remove it first.")
    for old in [*(remove or []), *(rename or {})]:
        require_label(s, name, old)
    if remove:
        n.groups[name].remove(remove)
        for type_ in CATALOGUE:
            static = grid.components(n, type_).static
            if name in static:
                static.loc[static[name].isin(remove), name] = ""
    if rename:
        if any(not new.strip() for new in rename.values()):
            raise ActionError("A label needs a name.")
        try:
            n.groups[name].rename_component_names(**rename)
        except ValueError as error:
            raise ActionError(str(error)) from error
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
    """Add labels, or change the given values of those that exist."""
    if any(not name.strip() for name in labels):
        raise ActionError("A label needs a name.")
    if not labels:
        return
    old = groups.table(n, group)
    new = pd.DataFrame.from_dict(labels, orient="index")
    kept = old.loc[old.index.intersection(new.index)]
    # A column that was not given keeps its value, but a given one can become empty.
    rows = {
        name: {**(kept.loc[name].to_dict() if name in kept.index else {}), **values}
        for name, values in labels.items()
    }
    table = pd.DataFrame.from_dict(rows, orient="index")
    table = table.reindex(
        columns=[*old.columns, *table.columns.difference(old.columns)]
    )
    for column in table:
        if column not in new and column in old:
            continue
        table[column] = as_column(table[column])
    order = [*old.index, *(name for name in labels if name not in old.index)]
    every = pd.concat([old.drop(kept.index), table]).reindex(order)
    for column in every:
        every[column] = as_column(every[column])
    # Replacing rows drops their time series, which a file can have.
    series = dict(n.groups[group].dynamic)
    try:
        n.groups[group].add(
            every.index, overwrite=True, **{str(c): every[c] for c in every}
        )
        n.groups[group].dynamic.update(series)
    except (ValueError, TypeError) as error:
        raise ActionError(str(error)) from error


def as_column(values: pd.Series) -> pd.Series:
    """Numbers if all are, or else text."""
    blank = values.isna() | values.eq("")
    given = values[~blank]
    if given.empty:
        return pd.Series("", index=values.index)
    numbers = pd.to_numeric(given, errors="coerce")
    if numbers.notna().all():
        return numbers.astype(float).reindex(values.index)
    return values.where(~blank, "").astype(str)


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
    if group == "bus":
        raise ActionError("Change the attribute `bus` with update_components.")
    if label is not None:
        require_label(s, group, label)
    elif group != "carrier":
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
            continue
        static = grid.components(n, type_).static
        if group not in static:
            static[group] = pd.Series("", index=static.index, dtype=str)
        rows = static.index.get_level_values("name").isin(chosen)
        static.loc[rows, group] = label or ""
    return {"assigned": len(components), "group": group, "label": label}
