"""Tell whether two networks have the same inputs, also in another session."""

import json
from hashlib import blake2b
from typing import Any

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import settings

NO_INPUTS = {"Shape", "SubNetwork"}
"""Components that the optimization does not use."""
LOOKS = {"color", "nice_name"}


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
    known = [str(n) for n in carriers if n in defaults and n not in LOOKS]
    differs = [carriers[name] != defaults[name] for name in known]
    return pd.concat(differs, axis=1).any(axis=1)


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
    for c in sorted(n.components, key=lambda c: str(c.name)):
        if c.name in NO_INPUTS or c.static.empty:
            continue
        static = c.static.sort_index()
        if c.name == "Carrier":
            static = static[is_set(static, c.defaults["default"])]
        add(str(c.name), json.dumps([str(name) for name in static.index]).encode())
        inputs = c.defaults.index[c.defaults.status.str.startswith("Input")]
        for attribute in sorted(inputs.difference(list(LOOKS))):
            if attribute in static:
                add(attribute, as_bytes(static[attribute]))
            series = c.dynamic.get(attribute)
            if series is not None and not series.empty:
                series = series.sort_index(axis=1)
                names = json.dumps([str(name) for name in series.columns])
                add(f"{attribute} of", names.encode())
                add(f"{attribute} over time", as_bytes(series))
    overrides: Any = n.optimize.overrides
    own = {
        "settings": settings.changed(n),
        "overrides": {str(name): overrides[name] for name in overrides},
    }
    add("own", json.dumps(own, sort_keys=True, default=str).encode())
    return found.hexdigest()
