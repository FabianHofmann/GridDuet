"""Tell whether two networks have the same inputs, also in another session."""

import json
from hashlib import blake2b
from typing import Any

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import settings
from gridduet.core.overrides import all_columns

NO_INPUTS = {"Shape", "SubNetwork"}
"""Components that the optimization does not use."""
LOOKS = {"color", "nice_name"}
BY_RUNS = {"control"}
"""An input that each run sets, only for the power flow."""


def as_bytes(values: pd.Series | pd.DataFrame) -> bytes:
    """The same before and after a file, which can change the type of a column."""
    array = values.to_numpy()
    if array.dtype.kind in "biuf":
        return np.ascontiguousarray(array, dtype=float).tobytes()
    return json.dumps(
        ["" if pd.isna(value) else str(value) for value in array.ravel()]
    ).encode()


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
    if attribute in static and len(steady):
        static[attribute] = steady.combine_first(static[attribute]).reindex(
            static.index
        )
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
        tables.append(n.scenario_weightings)
    for table in tables:
        for column in sorted(table.columns, key=str):
            add(str(column), as_bytes(table[column]))
    own_columns = read_by_constraints(n)
    for c in sorted(n.components, key=lambda c: str(c.name)):
        if c.name in NO_INPUTS or c.static.empty:
            continue
        static = c.static.sort_index().copy()
        if c.name == "Carrier":
            static = static[is_set(static, c.defaults["default"])]
        add(str(c.name), json.dumps([str(name) for name in static.index]).encode())
        inputs = set(c.defaults.index[c.defaults.status.str.startswith("Input")])
        for attribute in sorted(
            (inputs | own_columns.get(c.name, set())) - LOOKS - BY_RUNS
        ):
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
