"""Composites: technologies made of several components, defined once as a type."""

from typing import Annotated, Any, Literal, TypedDict, cast

import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field
from pypsa.components import types

from gridduet.core import grid, groups
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import ActionError, Json, Value
from gridduet.core.registry import action
from gridduet.core.session import Session
from gridduet.core.where import Wanted, buses_for, each_bus, few, repeat

EXAMPLE = """\
name: battery
description: a battery whose charger and discharger share one inverter
parameters:
  bus: null
  efficiency: 0.95
  max_hours: 8
  capital_cost_power: 0
  capital_cost_energy: 0
components:
  Bus:
    dc: {carrier: battery}
  Link:
    charger: {bus0: $bus, bus1: "@dc", carrier: battery, efficiency: $efficiency,
              p_nom_extendable: true, capital_cost: $capital_cost_power}
    discharger: {bus0: "@dc", bus1: $bus, carrier: battery, efficiency: $efficiency,
                 p_nom_extendable: true}
  Store:
    store: {bus: "@dc", carrier: battery, e_nom_extendable: true, e_cyclic: true,
            capital_cost: $capital_cost_energy}
math:
  constraints:
    battery_inverter:
      description: the charger and the discharger share one rating
      dims: [scenario, battery]
      expression: >-
        at(links_p_nom_effective, by=battery[charger])
        == at(links_p_nom_effective, by=battery[discharger])
    battery_duration:
      description: the store holds at most max_hours of discharge
      dims: [scenario, battery]
      expression: >-
        at(stores_e_nom_effective, by=battery[store])
        <= battery_max_hours * at(links_p_nom_effective, by=battery[discharger])
"""


class Parameter(TypedDict):
    name: str
    kind: Literal["number", "integer", "boolean", "text", "bus"]
    default: Value
    required: bool


class CompositeMember(TypedDict):
    """A component of a composite."""

    part: str
    type: ComponentType
    name: str


class CompositeInfo(TypedDict):
    name: str
    values: dict[str, Value]
    series: list[str]
    """Parameters that change over time. They have no value here."""
    members: list[CompositeMember]


class CompositePart(TypedDict):
    """What each composite of a type has."""

    name: str
    type: ComponentType
    buses: dict[str, str]
    """What each end is connected to: `@part`, `$parameter` or the name of a bus."""


class CompositeRule(TypedDict):
    """A constraint, variable or expression that a composite type adds."""

    name: str
    kind: Literal["constraint", "variable", "expression"]
    description: str
    expression: str


class CompositeTypeInfo(TypedDict):
    name: str
    description: str
    definition: str
    """As YAML."""
    parameters: list[Parameter]
    parts: list[CompositePart]
    math: list[CompositeRule]
    total: int
    """How many composites there are. The list may be shorter."""
    composites: list[CompositeInfo]
    problem: str | None
    """Set if a composite is not complete, so that PyPSA cannot optimize it."""


def composite_types(n: Any, limit: int) -> list[CompositeTypeInfo]:
    found: dict[str, dict[str, list[CompositeMember]]] = {}
    for type_ in CATALOGUE:
        for member, instance, part, kind in parts_of(n, type_):
            found.setdefault(kind, {}).setdefault(instance, []).append(
                {"part": part, "type": type_, "name": member}
            )
    result: list[CompositeTypeInfo] = []
    for name in n.composites:
        composite = n.composites[name]
        definition = composite.definition
        values, problem = pd.DataFrame(), None
        try:
            values = composite.static
        except (KeyError, ValueError) as error:
            problem = str(error)
        series = over_time(n, definition, found.get(name, {}))
        result.append(
            {
                "name": name,
                "description": definition["description"],
                "definition": to_yaml(definition),
                "parameters": parameters(definition),
                "parts": parts(definition),
                "math": rules(definition),
                "total": len(found.get(name, {})),
                "composites": [
                    {
                        "name": instance,
                        "values": {
                            str(k): None
                            if k in series.get(instance, [])
                            else grid.to_json(v)
                            for k, v in values.loc[instance].items()
                        }
                        if instance in values.index
                        else {},
                        "series": series.get(instance, []),
                        "members": members,
                    }
                    for instance, members in list(found.get(name, {}).items())[:limit]
                ],
                "problem": problem,
            }
        )
    return result


def over_time(
    n: Any, definition: Json, composites: dict[str, list[CompositeMember]]
) -> dict[str, list[str]]:
    """The parameters of each composite that are a time series."""
    result: dict[str, list[str]] = {}
    for parameter in definition["parameters"]:
        type_, part, attribute = places(definition, parameter)[0]
        dynamic = grid.components(n, type_).dynamic
        varying = set(dynamic[attribute].columns) if attribute in dynamic else set()
        if not varying:
            continue
        for instance, members in composites.items():
            if any(m["part"] == part and m["name"] in varying for m in members):
                result.setdefault(instance, []).append(parameter)
    return result


def parts(definition: Json) -> list[CompositePart]:
    return [
        {
            "name": name,
            "type": type_,
            "buses": {
                key: str(value)
                for key, value in template.items()
                if grid.is_bus(key) and value
            },
        }
        for type_, members in definition["components"].items()
        for name, template in members.items()
    ]


def rules(definition: Json) -> list[CompositeRule]:
    kinds: dict[str, Literal["constraint", "variable", "expression"]] = {
        "constraints": "constraint",
        "variables": "variable",
        "expressions": "expression",
    }
    return [
        {
            "name": name,
            "kind": kind,
            "description": str(entry.get("description") or ""),
            "expression": " ".join(str(entry.get("expression") or "").split()),
        }
        for section, kind in kinds.items()
        for name, entry in ((definition.get("math") or {}).get(section) or {}).items()
    ]


def to_yaml(definition: Json) -> str:
    order = ("name", "description", "parameters", "components", "math")
    given = {key: definition[key] for key in order if definition.get(key)}
    return yaml.safe_dump(given, sort_keys=False, allow_unicode=True, width=100)


def places(definition: Json, parameter: str) -> list[tuple[ComponentType, str, str]]:
    """Where a parameter goes: the type, the part of the composite and its attribute."""
    found = [
        (type_, member, attribute)
        for type_, members in definition["components"].items()
        for member, template in members.items()
        for attribute, value in template.items()
        if value == f"${parameter}"
    ]
    if found:
        return found
    # Only the math reads it. PyPSA keeps it with the first part.
    type_, members = next(x for x in definition["components"].items() if x[1])
    return [(type_, next(iter(members)), f"{definition['name']}_{parameter}")]


def parameters(definition: Json) -> list[Parameter]:
    result: list[Parameter] = []
    for name, default in definition["parameters"].items():
        type_, _, attribute = places(definition, name)[0]
        defaults = types.get(type_).defaults
        kind: Any = "text"
        if grid.is_bus(attribute):
            kind = "bus"
        elif (attribute := of_port(attribute, defaults)) in defaults.index:
            kind = grid.value_kind(defaults.at[attribute, "dtype"])
        elif isinstance(default, bool):
            kind = "boolean"
        elif isinstance(default, int | float):
            kind = "number"
        result.append(
            {
                "name": name,
                "kind": kind,
                "default": grid.to_json(default),
                "required": default is None,
            }
        )
    return result


def of_port(attribute: str, defaults: pd.DataFrame) -> str:
    """A further port of a link, such as `efficiency2`, works like the first one."""
    if attribute in defaults.index:
        return attribute
    return attribute.rstrip("0123456789")


@action(
    summary=lambda s, definition, **_: (
        f"Define the composite type '{read(definition)[1]}'"
    ),
    edits_network=True,
)
def define_composite(
    s: Session,
    definition: Annotated[
        str,
        Field(
            description="YAML with `name`, `description`, `parameters` (each with its "
            "default, or null if it is required), `components` (per type such as Link, "
            "each part with its attributes, where `$bus` is a parameter and `@dc` "
            "another part) and optionally `math` with `variables`, `expressions` and "
            "`constraints`, all named `<name>_…`. get_groups has an example"
        ),
    ],
    replace: Annotated[
        bool, Field(description="Needed to change a type that exists")
    ] = False,
) -> Json:
    """Define a type of composite, or change one: a technology of several components.

    For example a battery of a bus, a charger, a discharger and a store, with a
    constraint that ties them. Then add composites with edit_composite.
    """
    content, name = read(definition)
    unknown = [t for t in content.get("components") or {} if t not in CATALOGUE]
    if unknown:
        raise ActionError(f"There is no component type '{unknown[0]}'.")
    if name in s.network.composites and not replace:
        raise ActionError(f"There is a composite type '{name}' already.")
    try:
        s.network.composites.register(content, overwrite=replace)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise ActionError(f"The definition does not work: {error}") from error
    return {"defined": name}


def read(definition: str) -> tuple[Json, str]:
    # PyPSA would also take the path of a file, which could be outside the workspace.
    try:
        content = yaml.safe_load(definition)
    except yaml.YAMLError as error:
        raise ActionError(f"This is no valid YAML: {error}") from error
    if not isinstance(content, dict) or not isinstance(content.get("name"), str):
        raise ActionError("The definition needs a `name`.")
    return content, content["name"]


class OneComposite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    values: dict[str, Any] = {}


def name_composites(
    s: Session,
    type: str,
    name: str,
    more: list[OneComposite] | None = None,
    for_each_bus: dict[str, Wanted] | None = None,
    scenario: str | None = None,
    **_: Any,
) -> str:
    names = [name]
    if for_each_bus is not None:
        names = [repeat(name, b) for b in buses_for(s.network, name, for_each_bus)]
    names += [one.name for one in more or []]
    known = groups.instances(s.network)
    is_new = [one not in known for one in names]
    verb = "Add" if all(is_new) else "Add or edit" if any(is_new) else "Edit"
    text = f"{verb} {type} '{name}'"
    if for_each_bus is not None:
        text += f" for {each_bus(for_each_bus)}"
    if more:
        text += f" and {len(more)} more"
    return text + (f" in {scenario}" if scenario else "")


@action(summary=name_composites, edits_network=True)
def edit_composite(
    s: Session,
    type: Annotated[str, Field(description="A composite type, see get_groups")],
    name: str,
    values: Annotated[
        dict[str, Any],
        Field(
            default_factory=dict,
            description="The parameters. A list with one value per snapshot sets a "
            "time series",
        ),
    ],
    more: Annotated[
        list[OneComposite] | None,
        Field(description="Others of this type to add or change in the same step"),
    ] = None,
    for_each_bus: Annotated[
        dict[str, Wanted] | None,
        Field(
            description="Repeat it for each bus that fits, for example "
            '{"bus_carrier": "AC"}, in the form of `where` in change_many. {bus} in '
            "`name` and in texts of `values` stands for the name of the bus"
        ),
    ] = None,
    scenario: Annotated[
        str | None,
        Field(description="Change only this scenario, by default all of them"),
    ] = None,
) -> Json:
    """Add a composite, such as a battery, or change the parameters of one.

    Do many of a type in one call, with `more` or `for_each_bus`. To remove one, use
    delete_components with one of its parts.
    """
    n: Any = s.network
    if type not in n.composites:
        raise ActionError(f"There is no composite type '{type}'.")
    if scenario is not None and scenario not in n.scenarios:
        raise ActionError(f"There is no scenario '{scenario}'.")
    definition = n.composites[type].definition
    known = {p["name"]: p for p in parameters(definition)}
    wanted = [(name, values)]
    if for_each_bus is not None:
        wanted = [
            (repeat(name, bus), repeat(values, bus))
            for bus in buses_for(n, name, for_each_bus)
        ]
    wanted += [(one.name, one.values) for one in more or []]
    existing = groups.instances(n)
    new: dict[str, Json] = {}
    changed: dict[str, Json] = {}
    for one, raw in wanted:
        if not one.strip():
            raise ActionError("A composite needs a name.")
        if one in new or one in changed:
            raise ActionError(f"'{one}' is there twice.")
        if unknown := [key for key in raw if key not in known]:
            raise ActionError(f"A {type} has no '{unknown[0]}', but {list(known)}.")
        given = {key: checked(n, known[key], value) for key, value in raw.items()}
        if one in existing:
            if existing[one][0] != type:
                raise ActionError(f"'{one}' is a {existing[one][0]}.")
            changed[one] = given
            continue
        if scenario is not None:
            raise ActionError("A new composite is in all scenarios.")
        missing = [k for k, p in known.items() if p["required"] and k not in given]
        if missing:
            raise ActionError(f"A {type} needs {', '.join(missing)}.")
        new[one] = given
    with groups.following_buses(n):
        change(n, definition, changed, scenario)
        add(n, type, new)
    instances = groups.instances(n)
    members = [ref for one, _ in wanted for ref in instances[one][1]]
    if not n.has_scenarios:
        by_type: dict[ComponentType, list[str]] = {}
        for type_, member in members:
            by_type.setdefault(cast(ComponentType, type_), []).append(member)
        for of_type, names in by_type.items():
            if of_type != "Bus":
                grid.check_buses(n, of_type, names)
    if len(wanted) > 1:
        return {"composites": few([one for one, _ in wanted])}
    parts = [{"type": t, "name": m} for t, m in members]
    return {"composite": wanted[0][0], "parts": parts}


def add(n: Any, type_: str, new: dict[str, Json]) -> None:
    """Add composites. Those with the same parameters are added at once."""
    alike: dict[tuple[tuple[str, bool], ...], list[str]] = {}
    for name, values in new.items():
        given = sorted((key, isinstance(value, list)) for key, value in values.items())
        alike.setdefault(tuple(given), []).append(name)
    for given_in_all, names in alike.items():
        columns = {
            key: pd.DataFrame({name: new[name][key] for name in names}, n.snapshots)
            if is_series
            else [new[name][key] for name in names]
            for key, is_series in given_in_all
        }
        try:
            n.add(type_, names, **columns)
        except (ValueError, TypeError, KeyError) as error:
            raise ActionError(str(error)) from error


def checked(n: Any, parameter: Parameter, value: Any) -> Any:
    name, kind = parameter["name"], parameter["kind"]
    if kind == "bus":
        if value not in grid.names(n, "Bus"):
            raise ActionError(f"'{name}': bus {value!r} does not exist.")
        return value
    if isinstance(value, list):
        if len(value) != len(n.snapshots):
            raise ActionError(f"'{name}' needs {len(n.snapshots)} values.")
        return [grid.coerce(name, kind, v) for v in value]
    return grid.coerce(name, kind, value)


def change(
    n: Any, definition: Json, changes: dict[str, Json], scenario: str | None
) -> None:
    """Change parameters of composites: `{name: {parameter: value}}`."""
    if not changes:
        return
    static = {
        (instance, type_, tag): member
        for type_ in definition["components"]
        for member, instance, tag, _ in parts_of(n, type_)
        if instance in changes
    }
    attributes: dict[ComponentType, dict[str, Json]] = {}
    own: dict[tuple[ComponentType, str], Json] = {}
    """Columns that only the math reads."""
    for name, values in changes.items():
        for parameter, value in values.items():
            for type_, part, attribute in places(definition, parameter):
                member = static.get((name, type_, part))
                if member is None:
                    raise ActionError(f"The composite '{name}' has no {part}.")
                if attribute in grid.inputs(n, type_).index:
                    of_type = attributes.setdefault(type_, {})
                    of_type.setdefault(member, {})[attribute] = value
                    continue
                if isinstance(value, list):
                    raise ActionError(f"'{parameter}' cannot be a time series.")
                own.setdefault((type_, attribute), {})[member] = value
    for type_, by_member in attributes.items():
        grid.set_values(n, type_, by_member, scenario)
    for (type_, attribute), by_member in own.items():
        table = grid.components(n, type_).static
        names = table.index.get_level_values("name")
        rows = names.isin(by_member)
        if scenario is not None:
            rows &= table.index.get_level_values("scenario") == scenario
        table.loc[rows, attribute] = [by_member[name] for name in names[rows]]


def parts_of(n: Any, type_: ComponentType) -> list[tuple[str, str, str, str]]:
    """Each component that is part of a composite, with that, its part and the type."""
    table = groups.first_scenario(n, grid.components(n, type_).static)
    if "composite_member" not in table:
        return []
    table = table[table.composite_type.fillna("") != ""]
    columns = [table.composite, table.composite_member, table.composite_type]
    return list(zip(table.index, *columns, strict=True))
