"""Read and change a PyPSA network in plain JSON values."""

import math
import re
from typing import Any, Literal, NotRequired, TypedDict

import numpy as np
import pandas as pd
import pypsa
from pypsa.constants import RE_INVARIANT_ATTRS
from pypsa.descriptors import _update_ports_component_attrs

from gridduet.core import labels, parts
from gridduet.core.catalogue import CATALOGUE, ComponentType

pypsa.options.future.string_dtype = True
pypsa.options.future.exclude_objective_constant = True

Json = dict[str, Any]

Value = str | int | float | bool | None
Amount = float | Literal["inf", "-inf"] | None
"""A number as `to_json` returns it: infinite as text, and None if it is not set."""
Kind = Literal["number", "integer", "boolean", "text"]


Change = Literal["set", "multiply", "add"]
Own = Literal["always", "with a length", "never"]


class Attribute(TypedDict):
    name: str
    label: str | None
    """In plain words, if there are some. The human sees it beside the name."""
    kind: Kind
    unit: str | None
    default: Value
    required: bool
    time_series: bool
    own: Own
    """Whether a new component `like` another one does not get its value."""
    description: str


class Item(TypedDict):
    type: ComponentType
    name: str
    values: dict[str, Value]
    composite: NotRequired[str]
    """The composite that it is a part of."""
    composite_type: NotRequired[str]
    series: NotRequired[dict[str, list[Value]]]
    series_attributes: NotRequired[list[str]]


class ActionError(Exception):
    """A request that cannot be fulfilled, with a message for the user."""


def to_json(value: Any) -> Any:
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None if math.isnan(value) else str(value)
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    return None if value is pd.NA else value


def snapshot_label(snapshot: Any) -> str:
    """The time, with the investment period before it if there are any."""
    if isinstance(snapshot, tuple):
        return " ".join(str(to_json(level)) for level in snapshot)
    return str(to_json(snapshot))


def components(n: pypsa.Network, type_: ComponentType) -> Any:
    return n.c[CATALOGUE[type_].plural]


def names(n: pypsa.Network, type_: ComponentType) -> pd.Index:
    """The names of all components of a type, which every scenario has."""
    index = components(n, type_).static.index
    return index.unique("name") if n.has_scenarios else index


def inputs(n: pypsa.Network, type_: ComponentType) -> pd.DataFrame:
    defaults = components(n, type_).defaults
    return defaults[defaults.status.str.startswith("Input")]


def value_kind(dtype: Any) -> Kind:
    kinds: dict[str, Kind] = {"f": "number", "i": "integer", "b": "boolean"}
    return kinds.get(np.dtype(dtype).kind, "text")


def describe(n: pypsa.Network, type_: ComponentType) -> list[Attribute]:
    return [
        {
            "name": str(attr),
            "label": labels.of(type_, str(attr)),
            "kind": value_kind(row["dtype"]),
            "unit": None if pd.isna(row.unit) else row.unit,
            "default": to_json(row.default),
            "required": "required" in row.status,
            "time_series": bool(row.varying),
            "own": own(type_, str(attr)),
            "description": row.description,
        }
        for attr, row in inputs(n, type_).iterrows()
    ]


def require(n: pypsa.Network, type_: ComponentType, name: str) -> None:
    if name not in names(n, type_):
        raise ActionError(f"{type_} '{name}' does not exist.")


def read(
    n: pypsa.Network, type_: ComponentType, names: list[str], with_series: bool = False
) -> list[Item]:
    """The input values that differ from the default, for many components at once."""
    c = components(n, type_)
    attrs = inputs(n, type_)
    table = c.static.loc[names]
    items: list[Item] = [{"type": type_, "name": x, "values": {}} for x in names]
    for attr in attrs.index.intersection(table.columns):
        default = to_json(attrs.at[attr, "default"])
        for item, raw in zip(items, table[attr].tolist(), strict=True):
            value = to_json(raw)
            if value != default:
                item["values"][attr] = value
    if "composite" in table and "composite_type" in table:
        kinds = table.composite_type.fillna("").tolist()
        for item, composite, kind in zip(items, table.composite, kinds, strict=True):
            if kind:
                item |= {"composite": str(composite), "composite_type": str(kind)}
    for attr in attrs.index[attrs.varying]:
        series = c.dynamic[attr]
        if series.columns.empty:
            continue
        for item in items:
            if item["name"] not in series.columns:
                continue
            if with_series:
                values = [to_json(v) for v in series[item["name"]].tolist()]
                item.setdefault("series", {})[attr] = values
            else:
                item.setdefault("series_attributes", []).append(attr)
    return items


def coerce(attr: str, kind: str, value: Any) -> Any:
    if kind == "text" and isinstance(value, str):
        return value
    if kind == "boolean" and isinstance(value, bool):
        return value
    if kind in {"number", "integer"} and not isinstance(value, bool):
        if value is None and kind == "number":
            return math.nan
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = None
        if number is not None and kind == "number":
            return number
        if number is not None and number.is_integer():
            return int(number)
    raise ActionError(f"'{attr}' needs a {kind}, got {value!r}.")


def set_values(
    n: pypsa.Network,
    type_: ComponentType,
    changes: dict[str, Json],
    scenario: str | None = None,
) -> None:
    """Set the values of many components at once: `{name: {attribute: value}}`.

    In one scenario, or in all of them with None.
    """
    check_scenario({attr for new in changes.values() for attr in new}, scenario)
    add_ports(n, type_, {attr: None for new in changes.values() for attr in new})
    parts.change(n, type_, scenario, lambda part: set_in_part(part, type_, changes))


def check_scenario(attrs: set[str], scenario: str | None) -> None:
    """Some attributes must be the same everywhere, or PyPSA cannot optimize."""
    if scenario is None:
        return
    for attr in sorted(attrs):
        if RE_INVARIANT_ATTRS.fullmatch(attr):
            raise ActionError(
                f"'{attr}' must be the same in all scenarios. Change it in all of them."
            )


def set_in_part(
    n: pypsa.Network, type_: ComponentType, changes: dict[str, Json]
) -> None:
    by_attr: dict[str, Json] = {}
    for name, values in changes.items():
        for attr, value in values.items():
            by_attr.setdefault(attr, {})[name] = value
    c = components(n, type_)
    attrs = inputs(n, type_).drop("name")
    for attr, given in by_attr.items():
        if attr not in attrs.index:
            raise ActionError(
                f"{type_} has no input attribute '{attr}'. See describe_type."
            )
        kind = value_kind(attrs.at[attr, "dtype"])
        series = {
            name: [coerce(attr, kind, v) for v in value]
            for name, value in given.items()
            if isinstance(value, list)
        }
        if series:
            check_series(n, c, attr, series)
        if attrs.at[attr, "varying"]:
            old = c.dynamic[attr].drop(columns=list(given), errors="ignore")
            new = pd.DataFrame(series, index=n.snapshots)
            c.dynamic[attr] = pd.concat([old, new], axis=1).rename_axis(
                columns=old.columns.name
            )
        constant = {
            name: coerce(attr, kind, value)
            for name, value in given.items()
            if name not in series
        }
        if constant:
            c.static.loc[list(constant), attr] = list(constant.values())
    check_buses(n, type_, list(changes))


def shift_values(
    n: pypsa.Network,
    type_: ComponentType,
    attr: str,
    names: list[str],
    change: Literal["multiply", "add"],
    value: Any,
    scenario: str | None = None,
) -> None:
    """Multiply or add to numbers, also to those in time series.

    In one scenario, or in all of them with None.
    """
    check_scenario({attr}, scenario)
    parts.change(
        n,
        type_,
        scenario,
        lambda part: shift_in_part(part, type_, attr, names, change, value),
    )


def change_values(
    n: pypsa.Network,
    type_: ComponentType,
    attr: str,
    names: list[str],
    change: Change,
    value: Any,
    scenario: str | None = None,
) -> None:
    """Change one attribute of many components in the same way."""
    if change == "set":
        set_values(n, type_, {name: {attr: value} for name in names}, scenario)
    else:
        shift_values(n, type_, attr, names, change, value, scenario)


def shift_in_part(
    n: pypsa.Network,
    type_: ComponentType,
    attr: str,
    names: list[str],
    change: Literal["multiply", "add"],
    value: Any,
) -> None:
    c = components(n, type_)
    attrs = inputs(n, type_)
    if attr not in attrs.index or value_kind(attrs.at[attr, "dtype"]) != "number":
        raise ActionError(f"{type_} has no input number '{attr}'. See describe_type.")
    amount = coerce(attr, "number", value)
    if not math.isfinite(amount):
        raise ActionError("Give a finite number.")

    def shifted(table: Any) -> Any:
        if change == "add":
            return table + amount
        # Zero times infinity would not be a number.
        return table * amount if amount else table.where(table.isna(), 0.0)

    c.static.loc[names, attr] = shifted(c.static.loc[names, attr])
    if attrs.at[attr, "varying"]:
        varying = c.dynamic[attr].columns.intersection(names)
        c.dynamic[attr] = c.dynamic[attr].assign(**shifted(c.dynamic[attr][varying]))


def check_series(
    n: pypsa.Network, c: Any, attr: str, series: dict[str, list[Any]]
) -> None:
    if not c.defaults.at[attr, "varying"]:
        raise ActionError(f"'{attr}' cannot be a time series.")
    for values in series.values():
        if len(values) != len(n.snapshots):
            raise ActionError(
                f"'{attr}' needs {len(n.snapshots)} values, got {len(values)}."
            )


def bus_attributes(n: pypsa.Network, type_: ComponentType) -> dict[str, bool]:
    """The attributes that connect a type to buses, and whether each is required.

    That is `bus`, or `bus0` and `bus1`, and more ports for links and processes.
    """
    status = inputs(n, type_).status
    return {
        attr: "required" in status[attr] for attr in status.index if is_bus(str(attr))
    }


def is_bus(attr: str) -> bool:
    return attr == "bus" or (attr.startswith("bus") and attr[3:].isdigit())


def add_ports(n: pypsa.Network, type_: ComponentType, values: Json) -> None:
    """Let links and processes connect more than two buses, with `bus2` and so on."""
    known = inputs(n, type_).index
    ports = [a for a in values if is_bus(a) and a not in known]
    if ports and type_ in n.controllable_branch_components:
        _update_ports_component_attrs(n, where=ports, c_name=type_)


def check_buses(n: pypsa.Network, type_: ComponentType, names: list[str]) -> None:
    table = components(n, type_).static.loc[names]
    for attr, required in bus_attributes(n, type_).items():
        wrong = ~table[attr].isin(n.buses.index)
        if not required:
            wrong &= table[attr] != ""
        for name, bus in table.loc[wrong, attr].items():
            raise ActionError(f"{type_} '{name}': bus '{bus}' does not exist.")
    if "bus0" in table:
        for name in table.index[table.bus0 == table.bus1]:
            raise ActionError(f"{type_} '{name}' needs two different buses.")


OWN = re.compile(
    r"name|length|[xyrgb]|inflow|p_init|[pse]_nom(_min)?|e_sum_(min|max)"
    r"|(e|state_of_charge)_initial.*|\w+_set"
)
"""What a component like another one does not share with it: its place, its size and
what depends on them, and its operation if that is fixed."""
COSTS = (
    "capital_cost",
    "overnight_cost",
    "fom_cost",
    "build_cost",
    "build_cost_overnight",
)


def own(type_: ComponentType, attr: str) -> Own:
    """Whether a new component like another one keeps its own value."""
    if type_ == "Load" and attr == "p_set":
        return "never"
    if is_bus(attr) or OWN.fullmatch(attr):
        return "always"
    # The cost of a line is that of its whole length. Others can have a length, too.
    if attr in COSTS and type_ in ("Line", "Link", "Process"):
        return "always" if type_ == "Line" else "with a length"
    return "never"


def copy_values(n: pypsa.Network, type_: ComponentType, source: str, to: str) -> None:
    """Give a component the carrier, the costs, the profile and so on of another one."""
    require(n, type_, source)
    c = components(n, type_)
    has_length = (
        "length" in c.static
        and (
            c.static.length[c.static.index.get_level_values("name") == source] > 0
        ).any()
    )
    kept = {"always", "with a length"} if has_length else {"always"}
    attrs = [a for a in inputs(n, type_).index if own(type_, str(a)) not in kept]
    for scenario in n.scenarios if n.has_scenarios else [None]:
        old, new = ((scenario, x) if scenario is not None else x for x in (source, to))
        for attr in attrs:
            if attr in c.static:
                c.static.at[new, attr] = c.static.at[old, attr]
            if attr in c.dynamic and old in c.dynamic[attr]:
                c.dynamic[attr][new] = c.dynamic[attr][old]


def create(
    n: pypsa.Network,
    type_: ComponentType,
    name: str,
    values: Json,
    like: str | None = None,
) -> None:
    if not name.strip():
        raise ActionError("A component needs a name.")
    if name in names(n, type_):
        raise ActionError(f"{type_} '{name}' already exists.")
    add_ports(n, type_, values)
    buses = {k: values[k] for k in bus_attributes(n, type_) if values.get(k)}
    known = names(n, "Bus")
    unknown = [b for b in buses.values() if b not in known]
    if unknown:
        raise ActionError(f"{type_} '{name}': bus {unknown[0]!r} does not exist.")
    n.add(type_, name, **buses)
    if like is not None:
        copy_values(n, type_, like, name)
    set_values(n, type_, {name: values})


def rename(n: pypsa.Network, type_: ComponentType, old: str, new: str) -> None:
    if not new.strip():
        raise ActionError("A component needs a name.")
    probe = parts.copy_network(n)
    probe.remove(type_, old)
    if new in names(probe, type_):
        raise ActionError(f"{type_} '{new}' already exists.")
    no_buses: Json = dict.fromkeys(bus_columns(components(n, type_)), "")
    probe.add(type_, new, **no_buses)
    components(n, type_).rename_component_names(**{old: new})


def bus_columns(c: Any) -> list[str]:
    return [a for a in c.static.columns if is_bus(a)]


def attached(n: pypsa.Network, buses: list[str]) -> list[tuple[str, str]]:
    found = []
    for c in n.components:
        if c.name in {"Bus", "SubNetwork"} or c.static.empty:
            continue
        columns = bus_columns(c)
        if columns:
            hit = c.static[columns].isin(buses).any(axis=1)
            index = c.static.index[hit]
            hits = index.unique("name") if n.has_scenarios else index
            found += [(c.name, name) for name in hits]
    return found


def users(n: pypsa.Network, carriers: list[str]) -> list[tuple[str, str]]:
    """The components with one of these carriers."""
    return [
        (c.name, name)
        for c in n.components
        if "carrier" in c.static and c.name != "SubNetwork"
        for name in c.static.index[c.static.carrier.isin(carriers)].unique("name")
    ]


def count_users(n: pypsa.Network, carriers: list[str]) -> int:
    tables = (c.static for c in n.components if "carrier" in c.static)
    return sum(int(table.carrier.isin(carriers).sum()) for table in tables)


def drop_results(n: pypsa.Network) -> None:
    if len(n.sub_networks):
        n.remove("SubNetwork", n.sub_networks.index.unique("name"))
    for c in n.components:
        outputs = c.defaults[c.defaults.status.str.startswith("Output")]
        for attr in outputs.index.intersection(list(c.dynamic)):
            c.dynamic[attr] = c.dynamic[attr].iloc[:, :0]
        for attr in outputs.index.intersection(c.static.columns):
            c.static[attr] = outputs.at[attr, "default"]
    n._objective = None
