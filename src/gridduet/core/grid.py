"""Read and change a PyPSA network in plain JSON values."""

import math
import re
from collections.abc import Sequence
from typing import Any, Literal, NamedTuple, NotRequired, TypedDict, cast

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
        # Many components can share one list, which is then read only once.
        lists = {id(v): v for v in given.values() if isinstance(v, list)}
        read_once = {
            key: np.array([coerce(attr, kind, v) for v in value])
            for key, value in lists.items()
        }
        series = {
            name: read_once[id(value)]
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
    shift_each(c, attr, change, pd.Series(amount, index=dict.fromkeys(names)))


def shift_each(
    c: Any, attr: str, change: Literal["multiply", "add"], amounts: pd.Series
) -> None:
    """Multiply or add to numbers, with an amount for each component."""

    def shifted(table: Any, amounts: Any) -> np.ndarray:
        old = table.to_numpy(float)
        if change == "add":
            return old + amounts
        # Zero times infinity would not be a number.
        with np.errstate(invalid="ignore"):
            return np.where((amounts == 0) & ~np.isnan(old), 0.0, old * amounts)

    names = amounts.index
    c.static.loc[names, attr] = shifted(c.static.loc[names, attr], amounts.to_numpy())
    if c.defaults.at[attr, "varying"]:
        table = c.dynamic[attr]
        varying = table.columns.intersection(names)
        values = shifted(table[varying], amounts[varying].to_numpy())
        new = pd.DataFrame(values, table.index, varying)
        c.dynamic[attr] = table.assign(**new)


def change_by(
    n: pypsa.Network,
    type_: ComponentType,
    attr: str,
    names: list[str],
    change: Change,
    value: float,
    times: str,
    scenario: str | None = None,
) -> None:
    """Change each component by `value` times another attribute of it."""
    check_scenario({attr}, scenario)
    attrs = inputs(n, type_)
    for each in (attr, times):
        if each not in attrs.index or value_kind(attrs.at[each, "dtype"]) != "number":
            raise ActionError(
                f"{type_} has no input number '{each}'. See describe_type."
            )
    names = list(dict.fromkeys(names))
    found: list[pd.Series] = []

    def edit(part: pypsa.Network) -> None:
        c = components(part, type_)
        # One with a series in another scenario has a constant one here.
        series = c.dynamic.get(times, pd.DataFrame())
        series = series[series.columns.intersection(names)]
        if (series.nunique(dropna=False) > 1).any():
            raise ActionError(f"'{times}' changes over time, so it is not one number.")
        numbers = c.static.loc[names, times].astype(float)
        if len(series):
            numbers[series.columns] = series.iloc[0]
        # Zero times infinity would not be a number.
        amounts = numbers * value if value else numbers.where(numbers.isna(), 0.0)
        if amounts.isna().any():
            raise ActionError(f"'{times}' of a {type_} is not set everywhere.")
        found.append(amounts)
        if RE_INVARIANT_ATTRS.fullmatch(attr) and not amounts.equals(found[0]):
            raise ActionError(
                f"'{attr}' must be the same in all scenarios, but '{times}' differs."
            )
        if change == "set":
            set_in_part(part, type_, {x: {attr: float(amounts[x])} for x in names})
        elif np.isfinite(amounts).all():
            shift_each(c, attr, change, amounts)
        else:
            raise ActionError(f"'{times}' of a {type_} has no limit, so it is no sum.")

    parts.change(n, type_, scenario, edit)


def check_series(
    n: pypsa.Network, c: Any, attr: str, series: dict[str, np.ndarray]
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


def copy_values(
    n: pypsa.Network, type_: ComponentType, sources: dict[str, str]
) -> None:
    """Give components what others have: the carrier, the costs, the profile and so on.

    `sources` has the other one by the name of each.
    """
    for source in dict.fromkeys(sources.values()):
        require(n, type_, source)
    c = components(n, type_)
    attrs = inputs(n, type_).index
    with_length: set[str] = set()
    if "length" in c.static:
        long = c.static.index[c.static.length > 0]
        with_length = set(long.get_level_values("name"))
    # Where the source has a length, some costs depend on it.
    for has_length in (False, True):
        pairs = {k: v for k, v in sources.items() if (v in with_length) == has_length}
        if not pairs:
            continue
        kept = {"always", "with a length"} if has_length else {"always"}
        copied = [a for a in attrs if own(type_, str(a)) not in kept]
        static = [a for a in copied if a in c.static]
        for scenario in n.scenarios if n.has_scenarios else [None]:
            old, new = (
                [(scenario, x) if scenario is not None else x for x in names]
                for names in (pairs.values(), pairs)
            )
            rows = c.static.index.get_indexer(old)
            for attr in static:
                c.static.loc[new, attr] = c.static[attr].iloc[rows].to_numpy()
            for attr in copied:
                if attr not in c.dynamic:
                    continue
                series = c.dynamic[attr]
                found = [k for k, x in enumerate(old) if x in series.columns]
                if not found:
                    continue
                given = series.iloc[
                    :, series.columns.get_indexer([old[k] for k in found])
                ]
                to = [new[k] for k in found]
                given.columns = (
                    pd.MultiIndex.from_tuples(cast(Any, to), names=series.columns.names)
                    if scenario is not None
                    else pd.Index(to, name=series.columns.name)
                )
                rest = series.drop(columns=to, errors="ignore")
                c.dynamic[attr] = pd.concat([rest, given], axis=1)


class NewComponent(NamedTuple):
    name: str
    values: Json
    like: str | None = None


def create(n: pypsa.Network, type_: ComponentType, new: Sequence[NewComponent]) -> None:
    """Create components of one type at once, because one by one takes much longer."""
    taken = set(names(n, type_))
    for one in new:
        if not one.name.strip():
            raise ActionError("A component needs a name.")
        if one.name in taken:
            raise ActionError(f"{type_} '{one.name}' already exists.")
        taken.add(one.name)
    add_ports(n, type_, {attr: None for one in new for attr in one.values})
    ports, known = bus_attributes(n, type_), set(names(n, "Bus"))
    for one in new:
        for port in ports:
            bus = one.values.get(port)
            if bus and bus not in known:
                raise ActionError(f"{type_} '{one.name}': bus {bus!r} does not exist.")
    buses: Any = {
        port: [one.values.get(port) or "" for one in new]
        for port in ports
        if any(one.values.get(port) for one in new)
    }
    n.add(type_, [one.name for one in new], **buses)
    waiting = {one.name: one.like for one in new if one.like is not None}
    while waiting:
        # One can be like another new one, which needs its own values first.
        ready = {k: v for k, v in waiting.items() if v not in waiting}
        if not ready:
            raise ActionError(f"{type_}: each is like another one of the new ones.")
        sources = {one.name: one.values for one in new if one.name in ready.values()}
        if sources:
            set_values(n, type_, sources)
        copy_values(n, type_, ready)
        waiting = {k: v for k, v in waiting.items() if k not in ready}
    set_values(n, type_, {one.name: one.values for one in new})


def rename(n: pypsa.Network, type_: ComponentType, new_names: dict[str, str]) -> None:
    """Give components other names, by the old ones. None can be a new one as well."""
    if any(not new.strip() for new in new_names.values()):
        raise ActionError("A component needs a name.")
    probe = parts.copy_network(n)
    probe.remove(type_, list(new_names))
    taken = set(names(probe, type_))
    for new in new_names.values():
        if new in taken:
            raise ActionError(f"{type_} '{new}' already exists.")
        taken.add(new)
    no_buses: Json = dict.fromkeys(bus_columns(components(n, type_)), "")
    probe.add(type_, list(new_names.values()), **no_buses)
    components(n, type_).rename_component_names(**new_names)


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
