"""Turn a solved network into tables and time series.

Which numbers a table has depends on the shape of the type: a branch has a loading, a
store has a highest energy. A new type of the catalogue gets its table from that.
"""

from typing import Literal, TypedDict

import pandas as pd
import pypsa

from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import Amount, Json, components, require, to_json


class Column(TypedDict):
    key: str
    label: str
    unit: str
    kind: Literal["text", "amount", "price", "share"]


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


class ResultTables(Head):
    tables: list[Table]


class ResultSeries(Head):
    snapshots: list[str]
    series: dict[str, Series]


ENERGY = ("e", "state_of_charge")


def result_series(n: pypsa.Network, type_: ComponentType, name: str) -> Json:
    require(n, type_, name)
    c = components(n, type_)
    units = c.defaults.unit
    return {
        "snapshots": [str(to_json(s)) for s in n.snapshots],
        "series": {
            attr: {
                "unit": None if pd.isna(units[attr]) else units[attr],
                "values": [to_json(v) for v in c.dynamic[attr][name]],
            }
            for attr in CATALOGUE[type_].result_series
            if name in c.dynamic[attr].columns
        },
    }


def result_tables(n: pypsa.Network, limit: int) -> list[Table]:
    """One table for each type that has results, at most `limit` rows each."""
    tables = (result_table(n, type_, limit) for type_ in CATALOGUE)
    return [table for table in tables if table is not None]


def result_table(n: pypsa.Network, type_: ComponentType, limit: int) -> Table | None:
    c = components(n, type_)
    info = CATALOGUE[type_]
    outputs = info.result_series
    if c.static.empty or (info.capacity is None and type_ != "Bus"):
        return None

    columns: list[Column] = []
    data: dict[str, pd.Series] = {}

    def add(
        key: str, label: str, unit: str, kind: Literal["amount", "price", "share"]
    ) -> None:
        columns.append({"key": key, "label": label, "unit": unit, "kind": kind})

    if type_ == "Bus":
        add("mean_price", "Mean price", "per MWh", "price")
        data["mean_price"] = c.dynamic.marginal_price.mean()
    if info.capacity:
        unit = c.defaults.unit[info.capacity]
        capacity = c.static[f"{info.capacity}_opt"]
        energy = [attr for attr in ENERGY if attr in outputs]
        if "p0" in outputs:
            add("max_loading", "Highest loading", "", "share")
            flow = c.dynamic.p0.abs().max()
            data["max_loading"] = flow / capacity.where(capacity > 0)
        elif energy:
            add("max_energy", "Highest energy", "MWh", "amount")
            data["max_energy"] = c.dynamic[energy[0]].max()
        else:
            add("energy", "Energy", "MWh", "amount")
            hours = n.snapshot_weightings.generators
            data["energy"] = c.dynamic.p.mul(hours, axis=0).sum()
        add("capacity", "Capacity", unit, "amount")
        data["capacity"] = capacity
    table = pd.DataFrame(data, index=c.static.index)
    table = table.sort_values(columns[0]["key"], ascending=False).head(limit)
    if "bus" in info.main_attributes:
        columns.insert(0, {"key": "bus", "label": "Bus", "unit": "", "kind": "text"})
        table.insert(0, "bus", c.static.bus)
    records = table.reset_index(names="name").to_dict("records")
    rows = [{str(k): to_json(v) for k, v in row.items()} for row in records]
    return {"type": type_, "columns": columns, "rows": rows}
