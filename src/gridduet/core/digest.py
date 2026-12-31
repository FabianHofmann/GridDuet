"""Tell whether two networks have the same inputs, also in another session."""

import json
import math
from hashlib import blake2b
from typing import Any

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import settings
from gridduet.core.overrides import all_columns

NO_INPUTS = {"Shape", "SubNetwork"}
"""Components that the optimization does not use."""
NUMBERS = (bool, int, float, np.number, np.bool_)
LOOKS = {"color", "nice_name"}
"""Of a carrier. Charts use them, and nothing else does."""
BY_TYPE = {
    "Line": ["r", "x", "b"],
    "Transformer": [
        "r",
        "x",
        "g",
        "b",
        "phase_shift",
        "s_nom",
        "tap_side",
        "tap_ratio",
    ],
}
"""What a run sets for those with a standard type."""


def as_bytes(values: pd.Series | pd.DataFrame) -> bytes:
    """The same before and after a file, which can change the type of a column."""
    array = values.to_numpy()
    if array.dtype.kind not in "biuf":
        cells = [None if pd.isna(cell) or cell == "" else cell for cell in array.flat]
        if not all(cell is None or isinstance(cell, NUMBERS) for cell in cells):
            return json.dumps([None if c is None else str(c) for c in cells]).encode()
        # Yes and no come back as numbers, if some have neither.
        array = np.array([math.nan if cell is None else cell for cell in cells], float)
    return np.ascontiguousarray(array, dtype=float).tobytes()


def without_run(n: pypsa.Network, name: str, static: pd.DataFrame) -> pd.DataFrame:
    """The inputs of a type without what a run writes into them."""
    if name == "Generator":
        # Each run chooses one for the power flow.
        static["control"] = static["control"].replace("Slack", "PQ")
    if name in BY_TYPE:
        columns = [column for column in BY_TYPE[name] if column in static]
        static[columns] = static[columns].astype(object)
        static.loc[static["type"] != "", columns] = None
    if name == "Line":
        carriers = n.c.buses.static["carrier"]
        if n.has_scenarios and len(carriers):
            carriers = carriers.xs(n.scenarios[0], level="scenario")
        of_bus = static["bus0"].map(carriers)
        static["carrier"] = static["carrier"].where(static["carrier"] != "", of_bus)
    return static


def is_set(carriers: pd.DataFrame, defaults: pd.Series) -> pd.Series:
    """Not only a name. Saving a network adds those that its components mention."""
    known = [str(name) for name in carriers if name not in LOOKS]
    differs = [
        carriers[name].notna() & (carriers[name] != defaults.get(name, 0))
        for name in known
    ]
    return pd.concat(differs, axis=1).any(axis=1)


def without_steady(
    static: pd.DataFrame, series: pd.DataFrame, attribute: str
) -> pd.DataFrame:
    """The series that vary, with the values of the others in `static`.

    A file does not have a series that is always at the default.
    """
    if series.empty:
        return series
    is_steady = (series == series.iloc[0]).all() | series.isna().all()
    steady = series.iloc[0][is_steady]
    steady = steady[steady.index.isin(static.index)]
    if attribute in static and len(steady):
        static[attribute] = static[attribute].astype(object)
        static.loc[steady.index, attribute] = steady
    return series.loc[:, ~is_steady].sort_index(axis=1)


def read_by_constraints(n: pypsa.Network) -> dict[str, set[str]]:
    """Columns that PyPSA does not know, but limits, overrides and composites do."""
    found: dict[str, set[str]] = {}
    for plural, column in all_columns(n).values():
        found.setdefault(str(n.c[plural].name), set()).add(column)
    prefixes = tuple(f"{name}_" for name in n.composites)
    for c in n.components:
        columns = {str(name) for name in [*c.static.columns, *c.dynamic]}
        own = {name for name in columns if name.startswith(prefixes)}
        found.setdefault(str(c.name), set()).update(own)
    limits = n.c.global_constraints.static
    found.setdefault("Carrier", set()).update(limits["carrier_attribute"].map(str))
    return found


def digest(n: pypsa.Network) -> str:
    """Of what is optimized and how: no results, labels, shapes or colours."""
    found = blake2b(digest_size=12)

    def add(name: str, content: bytes) -> None:
        found.update(f"{name} {len(content)} ".encode())
        found.update(content)

    add("snapshots", json.dumps([str(time) for time in n.snapshots]).encode())
    tables: list[pd.DataFrame] = [n.snapshot_weightings]
    if n.has_periods:
        tables.append(n.investment_period_weightings)
    if n.has_scenarios:
        tables.append(n.scenario_weightings.sort_index())
    for table in tables:
        for column in sorted(table.columns, key=str):
            add(str(column), as_bytes(table[column]))
    own_columns = read_by_constraints(n)
    for c in sorted(n.components, key=lambda c: str(c.name)):
        if c.name in NO_INPUTS or c.static.empty:
            continue
        static = without_run(n, str(c.name), c.static.sort_index().copy())
        if c.name == "Carrier":
            static = static[is_set(static, c.defaults["default"])]
        add(str(c.name), json.dumps([str(name) for name in static.index]).encode())
        inputs = set(c.defaults.index[c.defaults.status.str.startswith("Input")])
        for attribute in sorted((inputs | own_columns.get(c.name, set())) - LOOKS):
            series = c.dynamic.get(attribute)
            if series is not None:
                series = without_steady(static, series, attribute)
            if attribute in static:
                add(attribute, as_bytes(static[attribute]))
            if series is not None and not series.empty:
                names = json.dumps([str(name) for name in series.columns])
                add(f"{attribute} of", names.encode())
                add(f"{attribute} over time", as_bytes(series))
    overrides: Any = n.optimize.overrides
    composites = {str(name): n.composites[name].definition for name in n.composites}
    own = {
        "composites": composites,
        "settings": settings.changed(n),
        "overrides": {str(name): overrides[name] for name in overrides},
    }
    add("own", json.dumps(own, sort_keys=True, default=str).encode())
    return found.hexdigest()
