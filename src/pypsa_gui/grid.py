"""Read and change a PyPSA network in plain JSON values."""

import math
from typing import Any, Literal

import numpy as np
import pandas as pd
import pypsa

pypsa.options.future.string_dtype = True
pypsa.options.future.exclude_objective_constant = True

ComponentType = Literal["Bus", "Line", "Generator", "Load", "Store"]
Json = dict[str, Any]

LIST_NAMES: dict[ComponentType, str] = {
    "Bus": "buses",
    "Line": "lines",
    "Generator": "generators",
    "Load": "loads",
    "Store": "stores",
}
RESULTS_SHOWN = {
    "Bus": ["marginal_price"],
    "Line": ["p0"],
    "Generator": ["p"],
    "Load": ["p"],
    "Store": ["p", "e"],
}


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


def components(n: pypsa.Network, type_: ComponentType) -> Any:
    return n.c[LIST_NAMES[type_]]


def inputs(n: pypsa.Network, type_: ComponentType) -> pd.DataFrame:
    defaults = components(n, type_).defaults
    return defaults[defaults.status.str.startswith("Input")]


def value_kind(dtype: Any) -> str:
    kinds = {"f": "number", "i": "integer", "b": "boolean"}
    return kinds.get(np.dtype(dtype).kind, "text")


def describe(n: pypsa.Network, type_: ComponentType) -> list[Json]:
    return [
        {
            "name": attr,
            "kind": value_kind(row["dtype"]),
            "unit": None if pd.isna(row.unit) else row.unit,
            "default": to_json(row.default),
            "required": "required" in row.status,
            "time_series": bool(row.varying),
            "description": row.description,
        }
        for attr, row in inputs(n, type_).iterrows()
    ]


def require(n: pypsa.Network, type_: ComponentType, name: str) -> None:
    if name not in components(n, type_).static.index:
        raise ActionError(f"{type_} '{name}' does not exist.")


def read(n: pypsa.Network, type_: ComponentType, name: str, with_series: bool) -> Json:
    c = components(n, type_)
    attrs = inputs(n, type_)
    row = c.static.loc[name]
    values = {}
    for attr in attrs.index.intersection(c.static.columns):
        value, default = to_json(row[attr]), to_json(attrs.at[attr, "default"])
        if value != default:
            values[attr] = value
    series = {
        attr: c.dynamic[attr][name]
        for attr in attrs.index[attrs.varying]
        if name in c.dynamic[attr].columns
    }
    out: Json = {"type": type_, "name": name, "values": values}
    if series and with_series:
        out["series"] = {a: [to_json(v) for v in s] for a, s in series.items()}
    elif series:
        out["series_attributes"] = list(series)
    return out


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


def set_values(n: pypsa.Network, type_: ComponentType, name: str, values: Json) -> None:
    c = components(n, type_)
    attrs = inputs(n, type_).drop("name")
    for attr, value in values.items():
        if attr not in attrs.index:
            raise ActionError(
                f"{type_} has no input attribute '{attr}'. See describe_type."
            )
        kind = value_kind(attrs.at[attr, "dtype"])
        if isinstance(value, list):
            set_series(n, c, attr, name, [coerce(attr, kind, v) for v in value])
            continue
        value = coerce(attr, kind, value)
        if attrs.at[attr, "varying"] and name in c.dynamic[attr].columns:
            c.dynamic[attr] = c.dynamic[attr].drop(columns=name)
        c.static.loc[name, attr] = value
    check_buses(n, type_, name)


def set_series(
    n: pypsa.Network, c: Any, attr: str, name: str, values: list[Any]
) -> None:
    if not c.defaults.at[attr, "varying"]:
        raise ActionError(f"'{attr}' cannot be a time series.")
    if len(values) != len(n.snapshots):
        raise ActionError(
            f"'{attr}' needs {len(n.snapshots)} values, got {len(values)}."
        )
    c.dynamic[attr][name] = pd.Series(values, index=n.snapshots)


def check_buses(n: pypsa.Network, type_: ComponentType, name: str) -> None:
    row = components(n, type_).static.loc[name]
    buses = [row[a] for a in inputs(n, type_).index if a in {"bus", "bus0", "bus1"}]
    for bus in buses:
        if bus not in n.buses.index:
            raise ActionError(f"{type_} '{name}': bus '{bus}' does not exist.")
    if len(buses) != len(set(buses)):
        raise ActionError(f"{type_} '{name}' needs two different buses.")


def create(n: pypsa.Network, type_: ComponentType, name: str, values: Json) -> None:
    if not name.strip():
        raise ActionError("A component needs a name.")
    if name in components(n, type_).static.index:
        raise ActionError(f"{type_} '{name}' already exists.")
    buses = {k: v for k, v in values.items() if k in {"bus", "bus0", "bus1"}}
    unknown = [b for b in buses.values() if b not in n.buses.index]
    if unknown:
        raise ActionError(f"{type_} '{name}': bus {unknown[0]!r} does not exist.")
    n.add(type_, name, **buses)
    set_values(n, type_, name, values)


def rename(n: pypsa.Network, type_: ComponentType, old: str, new: str) -> None:
    if not new.strip():
        raise ActionError("A component needs a name.")
    probe = n.copy()
    probe.remove(type_, old)
    if new in components(probe, type_).static.index:
        raise ActionError(f"{type_} '{new}' already exists.")
    no_buses: Json = dict.fromkeys(bus_columns(components(n, type_)), "")
    probe.add(type_, new, **no_buses)
    components(n, type_).rename_component_names(**{old: new})


def bus_columns(c: Any) -> list[str]:
    return [a for a in c.static.columns if a.startswith("bus") and a[3:].isdigit()] + [
        a for a in c.static.columns if a == "bus"
    ]


def attached(n: pypsa.Network, buses: list[str]) -> list[tuple[str, str]]:
    found = []
    for c in n.components:
        if c.name in {"Bus", "SubNetwork"} or c.static.empty:
            continue
        columns = bus_columns(c)
        if columns:
            hit = c.static[columns].isin(buses).any(axis=1)
            found += [(c.name, name) for name in c.static.index[hit]]
    return found


def drop_results(n: pypsa.Network) -> None:
    if len(n.sub_networks):
        n.remove("SubNetwork", n.sub_networks.index)
    for c in n.components:
        outputs = c.defaults[c.defaults.status.str.startswith("Output")]
        for attr in outputs.index.intersection(list(c.dynamic)):
            c.dynamic[attr] = c.dynamic[attr].iloc[:, :0]
        for attr in outputs.index.intersection(c.static.columns):
            c.static[attr] = outputs.at[attr, "default"]
    n._objective = None


def is_supported(n: pypsa.Network) -> None:
    if n.has_scenarios or n.has_investment_periods:
        raise ActionError("Scenarios and investment periods are not supported yet.")


def result_series(n: pypsa.Network, type_: ComponentType, name: str) -> Json:
    require(n, type_, name)
    c = components(n, type_)
    units = c.defaults.unit
    return {
        "snapshots": [to_json(s) for s in n.snapshots],
        "series": {
            attr: {
                "unit": units[attr],
                "values": [to_json(v) for v in c.dynamic[attr][name]],
            }
            for attr in RESULTS_SHOWN[type_]
            if name in c.dynamic[attr].columns
        },
    }


def result_tables(n: pypsa.Network, limit: int) -> Json:
    hours = n.snapshot_weightings.generators
    capacity = n.lines.s_nom_opt.where(n.lines.s_nom_opt > 0)
    generators = pd.DataFrame(
        {
            "bus": n.generators.bus,
            "energy_mwh": n.generators_t.p.mul(hours, axis=0).sum(),
            "capacity_mw": n.generators.p_nom_opt,
        }
    )
    lines = pd.DataFrame(
        {
            "max_loading": n.lines_t.p0.abs().max() / capacity,
            "capacity_mva": n.lines.s_nom_opt,
        }
    )
    stores = pd.DataFrame(
        {"max_energy_mwh": n.stores_t.e.max(), "capacity_mwh": n.stores.e_nom_opt}
    )
    buses = pd.DataFrame({"mean_price": n.buses_t.marginal_price.mean()})
    tables = {
        "generators": generators.sort_values("energy_mwh", ascending=False),
        "lines": lines.sort_values("max_loading", ascending=False),
        "stores": stores,
        "buses": buses.sort_values("mean_price", ascending=False),
    }
    return {key: rows(table.head(limit)) for key, table in tables.items()}


def rows(table: pd.DataFrame) -> list[Json]:
    return [
        {"name": name, **{str(k): to_json(v) for k, v in row.items()}}
        for name, row in table.iterrows()
    ]
