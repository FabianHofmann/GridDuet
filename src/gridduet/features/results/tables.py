"""Turn a solved network into tables and time series.

The catalogue says what the table of a type measures, such as a loading or an energy.
"""

import re
from typing import Literal, NotRequired, TypedDict

import pandas as pd
import pypsa

from gridduet.core.catalogue import CATALOGUE, ComponentType, Measure
from gridduet.core.grid import (
    Amount,
    Json,
    bus_attributes,
    components,
    require,
    snapshot_label,
    to_json,
)
from gridduet.features.results import units

Kind = Literal["text", "amount", "price", "share"]


class Column(TypedDict):
    key: str
    label: str
    unit: str
    unit_key: str | None
    """If the unit differs between the rows, which of their values says it."""
    kind: Kind


class Table(TypedDict):
    type: ComponentType
    columns: list[Column]
    rows: list[dict[str, str | Amount]]


class Series(TypedDict):
    unit: str | None
    values: list[float | None]


class Head(TypedDict):
    outdated: bool
    objective: Amount
    currency: NotRequired[str | None]
    """Of money in a chart, if all of its networks have the same."""


class Exchange(TypedDict):
    """What a composite gives to a bus, or takes from it if it is negative.

    The buses are those outside of it, and those inside to which something else is
    connected.
    """

    composite: str
    bus: str
    amount: Amount
    unit: str


class ResultTables(Head):
    tables: list[Table]
    exchanges: list[Exchange]
    """The energy of each composite in the whole period."""


class ResultSeries(Head):
    snapshots: list[str]
    series: dict[str, Series]


LABELS: dict[Measure, tuple[str, str, Kind]] = {
    "price": ("Mean price", "per MWh", "price"),
    "loading": ("Highest loading", "", "share"),
    "level": ("Highest energy", "MWh", "amount"),
    "energy": ("Energy", "MWh", "amount"),
}


def output(n: pypsa.Network, type_: ComponentType, attr: str) -> pd.DataFrame:
    """An output of all components over time.

    PyPSA leaves out series that are zero throughout when it writes a file. Prices
    can also be unknown, and are NaN then.
    """
    c = components(n, type_)
    values = c.dynamic[attr]
    is_unknown = attr == "marginal_price" and values.empty and has_whole_units(n)
    fill = float("nan") if is_unknown else 0.0
    return values.reindex(columns=c.static.index, fill_value=fill)


def has_whole_units(n: pypsa.Network) -> bool:
    """Whether some units are on or off, or built as a whole.

    A solver finds no prices for such a problem.
    """
    for type_ in CATALOGUE:
        static = components(n, type_).static
        if "committable" in static:
            committed = static.committable.astype(bool)
            if (committed & ~static.committable_linearized.astype(bool)).any():
                return True
        if "build_mode" in static and (static.build_mode != "continuous").any():
            return True
        if (static.filter(regex="_nom_mod$") > 0).any(axis=None):
            return True
    return False


def hours_of(n: pypsa.Network, is_price: bool = False) -> pd.Series:
    """How many hours each snapshot stands for, which can differ between statistics.

    As in PyPSA, energy counts with the weighting of the generators, and money with that
    of the objective. So a mean power times all hours is the energy.
    """
    weights = n.snapshot_weightings
    return weights.objective if is_price else weights.generators


def time_mean(
    n: pypsa.Network, values: pd.DataFrame, is_price: bool = False
) -> pd.Series:
    """The mean over time. Some snapshots stand for more hours than others."""
    hours = hours_of(n, is_price)
    return values.mul(hours, axis=0).sum(skipna=False) / hours.sum()


def output_names(n: pypsa.Network, type_: ComponentType, name: str) -> list[str]:
    """The outputs of the catalogue, and one for each further bus of a link."""
    c = components(n, type_)
    ports = [
        f"p{attr[3:]}"
        for attr in bus_attributes(n, type_)
        if attr[3:] not in {"", "0", "1"} and c.static.at[name, attr]
    ]
    known = [*CATALOGUE[type_].result_series, *sorted(ports)]
    return [attr for attr in known if attr in c.dynamic]


def result_series(n: pypsa.Network, type_: ComponentType, name: str) -> Json:
    require(n, type_, name)
    c = components(n, type_)
    given = c.defaults.unit

    def unit(attr: str) -> str | None:
        if pd.isna(given[attr]):
            return None
        port = attr[1:] if re.fullmatch(r"p\d+", attr) else ""
        bus = f"bus{port}" if f"bus{port}" in c.static else "bus0"
        place = c.static.at[name, bus] if bus in c.static else name
        return units.adapt(str(given[attr]), units.of_buses(n, pd.Series([place]))[0])

    series = {
        attr: output(n, type_, attr)[name] for attr in output_names(n, type_, name)
    }
    return {
        "snapshots": [snapshot_label(s) for s in n.snapshots],
        "series": {
            attr: {
                "unit": unit(attr),
                "values": [to_json(v) for v in values],
            }
            for attr, values in series.items()
            if values.notna().any()
        },
    }


def result_tables(n: pypsa.Network, limit: int) -> list[Table]:
    """One table for each type that has results, at most `limit` rows each."""
    tables = (result_table(n, type_, limit) for type_ in CATALOGUE)
    return [table for table in tables if table is not None]


def result_table(n: pypsa.Network, type_: ComponentType, limit: int) -> Table | None:
    c = components(n, type_)
    info = CATALOGUE[type_]
    if c.static.empty or info.measure is None:
        return None
    measure, attr = info.measure
    series = output(n, type_, attr)
    capacity = c.static[f"{info.capacity}_opt"] if info.capacity else None

    if measure == "price":
        key, values = "mean_price", time_mean(n, series, is_price=True)
    elif measure == "loading":
        assert capacity is not None
        key, values = "max_loading", series.abs().max() / capacity.where(capacity > 0)
    elif measure == "level":
        key, values = "max_energy", series.max()
    else:
        hours = hours_of(n)
        key, values = "energy", series.mul(hours, axis=0).sum()

    label, unit, kind = LABELS[measure]
    columns: list[Column] = [
        {"key": key, "label": label, "unit": unit, "unit_key": None, "kind": kind}
    ]
    table = pd.DataFrame({key: values}, index=c.static.index)
    if info.capacity:
        unit = c.defaults.unit[info.capacity]
        columns.append(
            {
                "key": "capacity",
                "label": "Capacity",
                "unit": unit,
                "unit_key": None,
                "kind": "amount",
            }
        )
        table["capacity"] = capacity
    table = table.sort_values(key, ascending=False).head(limit)
    place = next((bus for bus in ("bus", "bus0") if bus in c.static), None)
    buses = c.static[place] if place else c.static.index.to_series()
    amounts = units.of_buses(n, buses)[table.index]
    if amounts.nunique() > 1:
        for column in columns:
            if column["unit"]:
                key = column["unit_key"] = f"{column['key']}_unit"
                known = {a: units.adapt(column["unit"], a) for a in amounts.unique()}
                table[key] = amounts.map(known)
                column["unit"] = ""
    else:
        for column in columns:
            column["unit"] = units.adapt(column["unit"], units.common(amounts))
    if "bus" in info.main_attributes:
        columns.insert(
            0,
            {
                "key": "bus",
                "label": "Bus",
                "unit": "",
                "unit_key": None,
                "kind": "text",
            },
        )
        table.insert(0, "bus", c.static.bus)
    records = table.reset_index(names="name").to_dict("records")
    rows = [{str(k): to_json(v) for k, v in row.items()} for row in records]
    return {"type": type_, "columns": columns, "rows": rows}
