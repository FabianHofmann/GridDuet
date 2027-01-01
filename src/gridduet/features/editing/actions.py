"""Read, create, change and delete components."""

from contextlib import nullcontext
from typing import Annotated, Any, Literal, NotRequired, TypedDict

import numpy as np
import pypsa
from pydantic import Field

from gridduet.core import checks, grid, groups, parts, shapes
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.digest import LOOKS
from gridduet.core.grid import ActionError, Attribute, Change, Item, Json
from gridduet.core.refs import Ref, label
from gridduet.core.registry import action
from gridduet.core.session import Session
from gridduet.core.where import (
    Many,
    Wanted,
    Where,
    buses_for,
    chosen,
    each_bus,
    few,
    named,
    repeat,
)
from gridduet.core.where import label as label_many
from gridduet.features.editing import csv_series

Scenario = Annotated[
    str | None, Field(description="Only in this scenario, by default in all")
]


PEAK = "{peak_demand}"
"""Stands for the highest demand at the bus in what is repeated for each bus."""


def crowd(
    type_: ComponentType,
    names: list[str] | None,
    where: dict[str, Wanted] | None = None,
) -> str:
    if where is not None:
        return label_many([Many(type=type_, where=where)])
    if names is not None and len(names) <= 3:
        return ", ".join(f"{type_} '{name}'" for name in names)
    count = "all" if names is None else len(names)
    return f"{count} {CATALOGUE[type_].plural.replace('_', ' ')}"


def briefly(value: Any) -> Any:
    return f"{len(value)} values over time" if isinstance(value, list) else value


def by(times: str | None) -> str:
    return "" if times is None else f" times {times}"


def within(scenario: str | None) -> str:
    return "" if scenario is None else f" in scenario '{scenario}'"


def require_scenario(s: Session, scenario: str | None) -> None:
    if scenario is not None and scenario not in s.network.scenarios:
        raise ActionError(f"There is no scenario '{scenario}'.")


def refuse_groups(s: Session, type_: ComponentType, attributes: set[str]) -> None:
    """Without those that are an attribute as well, such as the unit of a bus."""
    known = grid.components(s.network, type_).defaults.index
    for name in groups.custom(s.network):
        if name in attributes and name not in known:
            raise ActionError(
                f"'{name}' is a group and no attribute. Use assign_group, or "
                "`energy_carriers` of edit_group for all buses of an energy carrier."
            )


class Component(Ref):
    values: Annotated[
        dict[str, Any],
        Field(
            default_factory=dict,
            description="Attribute values. A list with one value per snapshot sets a "
            "time series. Use 'inf' for no limit and null for not set.",
        ),
    ]


class Update(Component):
    new_name: str | None = None


class New(Component):
    like: Annotated[
        str | None,
        Field(
            description="A component of the same type. Copies its carrier, costs, "
            "efficiency and profile over time. Not its buses, its size, its inflow and "
            "what depends on its length, such as the cost of a line. "
            "`values` count more"
        ),
    ] = None
    for_each_bus: Annotated[
        dict[str, Wanted] | None,
        Field(
            description="Create one at each bus that fits, for example "
            '{"bus_carrier": "AC"}, in the form of `where` in change_many. {bus} in '
            "`name` and in texts of `values` stands for the name of the bus. For "
            'example {"type": "Generator", "name": "{bus} solar", "values": {"bus": '
            '"{bus}", "carrier": "solar"}}. A new bus gets the place of the other. '
            "{peak_demand} as a value is the highest demand of the loads at the bus, "
            "and leaves out buses without one"
        ),
    ] = None


class Created(TypedDict):
    created: list[str]
    notes: list[str]
    """What is hardly meant like this, such as a wind farm without a profile."""


class Items(TypedDict):
    total: int
    items: list[Item]
    snapshots: NotRequired[list[str]]
    """Only together with time series."""


class Imported(TypedDict):
    imported: list[str]
    ignored: list[str]
    """Columns that are not the name of a component."""
    matched_by: Literal["time", "order"]
    """How the rows of the file were matched with the snapshots."""


def peak_demand(n: pypsa.Network) -> dict[str, float]:
    """What the loads at each bus need at most in one snapshot, in any scenario."""
    loads = n.c.loads.static
    if loads.empty:
        return {}
    demand = -n.get_switchable_as_dense("Load", "p_set") * loads["sign"]
    demand = demand.loc[:, loads["active"].astype(bool)]
    levels: list[Any] = [loads["bus"].reindex(demand.columns).to_numpy()]
    if n.has_scenarios:
        levels.append(demand.columns.get_level_values("scenario"))
    peaks = demand.T.groupby(levels).sum().max(axis=1)
    found = peaks.groupby(level=0).max()
    # Whole numbers, which are easy to read. More than needed does no harm.
    return {str(bus): float(np.ceil(peak)) for bus, peak in found.items() if peak > 0}


def places_for(n: pypsa.Network, c: New) -> tuple[list[str], dict[str, float]]:
    """The buses to create it at, and the highest demand there if it needs that."""
    buses = buses_for(n, c.name, c.for_each_bus or {})
    if PEAK not in c.values.values():
        return buses, {}
    peaks = peak_demand(n)
    buses = [bus for bus in buses if bus in peaks]
    if not buses:
        raise ActionError("None of these buses has a load with a demand.")
    return buses, peaks


def expand(n: pypsa.Network, components: list[New]) -> list[New]:
    """With one for each bus where that is asked for."""
    found: list[New] = []
    places: dict[str, groups.Place] = {}
    for c in components:
        if c.for_each_bus is None:
            found.append(c)
            continue
        if c.type == "Bus" and not places:
            places = groups.places_of_buses(n)
        buses, peaks = places_for(n, c)
        for bus in buses:
            values = {
                key: peaks[bus] if value == PEAK else repeat(value, bus)
                for key, value in c.values.items()
            }
            if c.type == "Bus":
                x, y = places[bus]
                values = {"x": x, "y": y} | values
            name, like = (repeat(text, bus) for text in (c.name, c.like))
            found.append(New(type=c.type, name=name, values=values, like=like))
    return found


def name_new(n: pypsa.Network, components: list[New]) -> str:
    """Of those that are repeated, only the first has its name there."""
    repeated = [c for c in components if c.for_each_bus is not None]
    single = [c for c in components if c.for_each_bus is None]
    parts = [label(single)] if single else []
    for c in repeated:
        where = c.for_each_bus or {}
        buses, _ = places_for(n, c)
        more = f" and {len(buses) - 1} more" if len(buses) > 1 else ""
        first = repeat(c.name, buses[0])
        parts.append(f"{c.type} '{first}'{more}, one for {each_bus(where)}")
    return " and ".join(parts)


def name_updates(components: list[Update]) -> str:
    renamed = [c for c in components if c.new_name not in {None, c.name}]
    edited = [c for c in components if c.values or c not in renamed]
    texts = [f"Edit {label(edited)}"] if edited else []
    if renamed:
        pairs = [f"{c.type} '{c.name}' to '{c.new_name}'" for c in renamed[:5]]
        more = f" and {len(renamed) - 5} more" if len(renamed) > 5 else ""
        texts.append(f"Rename {', '.join(pairs)}{more}")
    return ". ".join(texts)


def tell_attributes(s: Session, answer: Any) -> Json:
    """The same in half the words, by name."""

    def about(each: Json) -> str:
        words = [each["kind"]]
        if each["unit"]:
            words.append(f"in {each['unit']}")
        if each["time_series"]:
            words.append("or a time series")
        if each["required"]:
            words.append("(required)")
        elif each["default"] not in (None, ""):
            words.append(f"(default {each['default']})")
        return f"{' '.join(words)}: {each['description']}"

    return {each["name"]: about(each) for each in answer}


@action(tell=tell_attributes)
def describe_type(s: Session, type: ComponentType) -> list[Attribute]:
    """List the input attributes of a component type: unit, default and meaning."""
    return grid.describe(s.network, type)


@action()
def get_components(
    s: Session,
    type: ComponentType | None = None,
    names: list[str] | None = None,
    where: Annotated[
        dict[str, Wanted] | None,
        Field(description="Only those that fit, as in change_many. Needs a `type`"),
    ] = None,
    include_series: Annotated[
        bool, Field(description="Return the values of time series as well")
    ] = False,
    limit: Annotated[int, Field(ge=1)] = 100,
    offset: Annotated[int, Field(ge=0)] = 0,
    scenario: Annotated[
        str | None, Field(description="By default the one that the human sees")
    ] = None,
) -> Items:
    """Get components and their input values, optionally by type and names.

    Attributes at their default value are left out; see describe_type.
    """
    require_scenario(s, scenario)
    shown = parts.one_scenario(s.network, scenario) if scenario else s.inputs
    if where is not None:
        if type is None:
            raise ActionError("Give the `type` for `where`.")
        shown_scenario = scenario or s.shown_in(s.network)[0]
        names = named(s.network, type, names, where, shown_scenario)
    wanted = None if names is None else set(names)
    total = 0
    items: list[Item] = []
    for t in [type] if type else CATALOGUE:
        found = [
            name
            for name in grid.names(s.network, t)
            if wanted is None or name in wanted
        ]
        start = max(0, offset - total)
        page = found[start : start + limit - len(items)]
        items += grid.read(shown, t, page, include_series)
        total += len(found)
    result: Items = {"total": total, "items": items}
    if include_series:
        result["snapshots"] = [grid.snapshot_label(x) for x in s.network.snapshots]
    return result


@action(
    summary=lambda s, components, updates=(): (
        f"Create {name_new(s.network, components)}"
        + (f". {name_updates(updates)}" if updates else "")
    ),
    edits_network=True,
)
def create_components(
    s: Session,
    components: Annotated[list[New], Field(min_length=1)],
    updates: Annotated[
        list[Update] | None,
        Field(
            description="What changes in others in the same step, such as "
            "`co2_emissions` of the carriers for a limit"
        ),
    ] = None,
) -> Created:
    """Create components. All are created, or none if one is invalid.

    Create all in one call, not one by one. To add the same at many buses, list it once
    with `for_each_bus`. Buses use `x` for longitude and
    `y` for latitude. A link or process can connect more buses with `bus2`, `bus3` and
    so on, each with its own `efficiency2` or `rate2`. Prefer a Store with `max_hours`
    to a StorageUnit, which PyPSA is going to remove. Generators that depend on the
    weather need a profile as `p_max_pu`: take the one of a similar component with
    `like`, or give a series. Read the `notes` in the answer.
    """
    new = expand(s.network, components)
    by_type: dict[ComponentType, list[grid.NewComponent]] = {}
    # The others need the buses.
    for c in sorted(new, key=lambda c: c.type != "Bus"):
        one = grid.NewComponent(c.name, c.values, c.like)
        by_type.setdefault(c.type, []).append(one)
    with groups.following_buses(s.network):
        for type_, found in by_type.items():
            grid.create(s.network, type_, found)
    if updates:
        apply(s, updates)
    names = [c.name for c in new]
    return {"created": few(names), "notes": checks.about(s.network, names)}


@action(
    summary=lambda s, components, scenario=None: (
        f"{name_updates(components)}{within(scenario)}"
    ),
    edits_network=True,
    keeps_results=lambda s, components, **_: all(
        c.type == "Carrier" and c.new_name is None and LOOKS.issuperset(c.values)
        for c in components
    ),
)
def update_components(
    s: Session,
    components: Annotated[list[Update], Field(min_length=1)],
    scenario: Scenario = None,
) -> Json:
    """Change values of components, or rename them. All change, or none.

    Change all in one call, not one by one. To give many the same value, use
    change_many, which can find them by what they have in common.
    Charts call technologies and energy carriers by the `nice_name` of their Carrier,
    and paint them in its `color`. To set only these keeps the results up to date, and
    charts that compare several networks take them from the shown one.
    """
    require_scenario(s, scenario)
    apply(s, components, scenario)
    updated = few([c.new_name or c.name for c in components])
    if not {c.type for c in components} & {"Carrier", "GlobalConstraint"}:
        return {"updated": updated}
    limits = s.network.c.global_constraints.names
    return {"updated": updated, "notes": checks.about(s.network, limits)}


def apply(s: Session, components: list[Update], scenario: str | None = None) -> None:
    changes: dict[str, dict[str, Json]] = {}
    for c in components:
        grid.require(s.network, c.type, c.name)
        # A component can be listed twice. Its last value counts.
        changes.setdefault(c.type, {}).setdefault(c.name, {}).update(c.values)
    for c in components:
        if "name" in c.values:
            raise ActionError("Give a new name as `new_name`, beside `values`.")
        refuse_groups(s, c.type, set(c.values))
    with groups.following_buses(s.network):
        for type_, values in changes.items():
            grid.set_values(s.network, type_, values, scenario)
    renames: dict[ComponentType, dict[str, str]] = {}
    for c in components:
        if c.new_name is not None and c.new_name != c.name:
            of_type = renames.setdefault(c.type, {})
            if of_type.setdefault(c.name, c.new_name) != c.new_name:
                raise ActionError(f"{c.type} '{c.name}' cannot get two new names.")
    for type_, new_names in renames.items():
        # One can get the old name of another one, but only after that has a new one.
        is_chain = not new_names.keys().isdisjoint(new_names.values())
        steps = [{k: v} for k, v in new_names.items()] if is_chain else [new_names]
        for step in steps:
            shapes.follow_renames(s.network, type_, step)
            grid.rename(s.network, type_, step)
            s.follow_renames([(type_, old, new) for old, new in step.items()])


@action(
    summary=lambda s, type, attribute, change, value, names=None, where=None, **more: (
        f"{change.capitalize()} {attribute} of {crowd(type, names, where)}: "
        f"{briefly(value)}{by(more.get('times'))}{within(more.get('scenario'))}"
    ),
    edits_network=True,
    keeps_results=lambda s, type, attribute, **_: (
        type == "Carrier" and attribute in LOOKS
    ),
)
def change_many(
    s: Session,
    type: ComponentType,
    attribute: str,
    change: Change,
    value: Annotated[
        Any,
        Field(
            description="A number, text or boolean. For `set` also a list with one "
            "number for each snapshot, 'inf' for no limit or null for not set"
        ),
    ],
    names: Annotated[
        list[str] | None, Field(description="By default all of the type")
    ] = None,
    where: Where | None = None,
    times: Annotated[
        str | None,
        Field(
            description="An attribute of each component that `value` is multiplied "
            "with. For example, 40 per km for the capital_cost of lines is value 40 "
            "times `length`, and to set s_nom_min to s_nom is value 1 times `s_nom`"
        ),
    ] = None,
    scenario: Scenario = None,
) -> Json:
    """Change one attribute of many components at once, for example scale all loads.

    Choose them with `where`, for example all solar in one country, instead of listing
    their names. `multiply` and `add` also change each value of a time series. `set`
    replaces it.
    """
    require_scenario(s, scenario)
    refuse_groups(s, type, {attribute})
    names = named(s.network, type, names, where, scenario)
    changed = list(grid.names(s.network, type)) if names is None else names
    for name in changed:
        grid.require(s.network, type, name)
    if not changed:
        raise ActionError(f"There is no {type}.")
    if times is not None:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ActionError("With `times`, `value` must be a number.")
        grid.change_by(
            s.network, type, attribute, changed, change, value, times, scenario
        )
        return {"changed": len(changed)}
    with groups.following_buses(s.network) if change == "set" else nullcontext():
        grid.change_values(s.network, type, attribute, changed, change, value, scenario)
    return {"changed": len(changed)}


@action(
    summary=lambda s, type, attribute, scenario=None, **_: (
        f"Import {attribute} of {crowd(type, None)} from CSV{within(scenario)}"
    ),
    edits_network=True,
)
def import_time_series(
    s: Session,
    type: ComponentType,
    attribute: str,
    path: Annotated[
        str | None, Field(description="A .csv file in the workspace folder")
    ] = None,
    csv: Annotated[str | None, Field(description="The text, instead of a file")] = None,
    names: Annotated[
        list[str] | None,
        Field(description="Components for the columns, by default as in the header"),
    ] = None,
    scenario: Scenario = None,
) -> Imported:
    """Set a time series of many components from CSV, one column for each component.

    Rows are matched by the times in the first column. Without times, or with those of
    another year, there must be one row for each snapshot, in their order. With
    investment periods, give the rows of one period, which all of them get, or a column
    `period` before the times.
    """
    require_scenario(s, scenario)
    if (path is None) == (csv is None):
        raise ActionError("Give either `path` or `csv`.")
    if path is not None:
        file = s.file(path, ".csv")
        if not file.is_file():
            raise ActionError(f"The file '{path}' does not exist.")
        csv = file.read_text(errors="replace")
    table, matched_by = csv_series.read(csv or "", s.network.snapshots)
    if names is not None:
        if len(names) != len(table.columns):
            raise ActionError(
                f"The CSV file has {len(table.columns)} columns with values, "
                f"but {len(names)} components were given."
            )
        for name in names:
            grid.require(s.network, type, name)
        table = table.set_axis(names, axis=1)
    known = table.columns.isin(grid.names(s.network, type))
    if not known.any():
        raise ActionError(f"No column has the name of a {type}.")
    imported = table.columns[known]
    values = {name: {attribute: table[name].tolist()} for name in imported}
    grid.set_values(s.network, type, values, scenario)
    return {
        "imported": list(imported),
        "ignored": list(table.columns[~known]),
        "matched_by": matched_by,
    }


AllOf = Annotated[
    list[Many] | None,
    Field(description="All that fit, such as all solar in one country"),
]


def deletions(s: Session, components: list[Ref]) -> list[tuple[str, str]]:
    """With what is attached to buses, and with the rest of a composite.

    PyPSA cannot optimize with a part of a composite.
    """
    for c in components:
        grid.require(s.network, c.type, c.name)
    found = dict.fromkeys((c.type, c.name) for c in components)
    composites = [members for _, members in groups.instances(s.network).values()]
    size = 0
    while size < len(found):
        size = len(found)
        buses = [name for type_, name in found if type_ == "Bus"]
        found.update(dict.fromkeys(grid.attached(s.network, buses)))
        for members in composites:
            if not found.keys().isdisjoint(members):
                found.update(dict.fromkeys(members))
    return list(found)


def settle_delete(
    s: Session, components: list[Ref] | None = None, all_of: list[Many] | None = None
) -> Json:
    """What the human confirms is this list, whatever fits by then."""
    return {"components": chosen(s.network, components, all_of), "all_of": None}


def confirm_delete(
    s: Session, components: list[Ref] | None = None, all_of: list[Many] | None = None
) -> str:
    components = chosen(s.network, components, all_of)
    extra = deletions(s, components)[len({(c.type, c.name) for c in components}) :]
    many = f"{len(components)} components: " if len(components) > 5 else ""
    text = f"Delete {many}{label(components)}."
    if extra:
        attached = ", ".join(f"{t} '{name}'" for t, name in extra[:10])
        more = f" and {len(extra) - 10} more" if len(extra) > 10 else ""
        text += f" This also deletes what belongs to it: {attached}{more}."
    carriers = [c.name for c in components if c.type == "Carrier"]
    users = grid.count_users(s.inputs, carriers) if carriers else 0
    if users:
        text += f" {users} components still use it, and would lose its emissions."
    return text


@action(
    summary=lambda s, components=None, all_of=None: (
        f"Delete {label(chosen(s.network, components, all_of))}"
    ),
    edits_network=True,
    confirm=confirm_delete,
    settle=settle_delete,
)
def delete_components(
    s: Session, components: list[Ref] | None = None, all_of: AllOf = None
) -> Json:
    """Delete components. Deleting a bus also deletes what is attached to it, and
    deleting a part of a composite deletes all of it.

    Without a preview of your changes, the human must confirm this in the GUI.
    """
    found = deletions(s, chosen(s.network, components, all_of))
    by_type: dict[str, list[str]] = {}
    for type_, name in found:
        by_type.setdefault(type_, []).append(name)
    for type_, names in by_type.items():
        s.network.remove(type_, names)
    return {"deleted": few([name for _, name in found])}
