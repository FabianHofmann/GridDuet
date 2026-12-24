"""Turn a solved network into tables and time series."""

from typing import TypedDict

import pandas as pd
import pypsa

from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import Json, components, require, to_json


class GeneratorRow(TypedDict):
    name: str
    bus: str
    energy_mwh: float | None
    capacity_mw: float | None


class LineRow(TypedDict):
    name: str
    max_loading: float | None
    capacity_mva: float | None


class StoreRow(TypedDict):
    name: str
    max_energy_mwh: float | None
    capacity_mwh: float | None


class BusRow(TypedDict):
    name: str
    mean_price: float | None


class Series(TypedDict):
    unit: str | None
    values: list[float | None]


class Head(TypedDict):
    outdated: bool
    objective: float | None


class ResultTables(Head):
    generators: list[GeneratorRow]
    lines: list[LineRow]
    stores: list[StoreRow]
    buses: list[BusRow]


class ResultSeries(Head):
    snapshots: list[str]
    series: dict[str, Series]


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
            for attr in CATALOGUE[type_].result_series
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
