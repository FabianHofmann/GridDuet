"""Change the inputs of a stage. Only values: never components or snapshots."""

from __future__ import annotations

from collections.abc import Mapping
from numbers import Real
from typing import Any

import numpy as np
import pandas as pd
import pypsa

from pypsa_workflows.handover import KINDS

Patch = Mapping[str, Mapping[str, Any]]
"""Component, attribute and value. A value is one for all, or a mapping from names to a
constant or to a list with one value for each snapshot."""


def attributes_of(n: pypsa.Network, patch: Patch) -> set[tuple[str, str]]:
    """Return the component and the attribute of each entry, and check that they exist.

    Raises
    ------
    ValueError
        If there is no such component or input, or if it would change the layout.
    """
    found = set()
    for component, entries in patch.items():
        if component not in KINDS:
            msg = f"PyPSA has no component '{component}'."
            raise ValueError(msg)
        defaults = n.components[component].defaults
        for attribute in entries:
            is_known = attribute in defaults.index
            if not is_known or not defaults.status[attribute].startswith("Input"):
                msg = f"{component} has no input '{attribute}'."
                raise ValueError(msg)
            if attribute == "name" or attribute.startswith("bus"):
                msg = (
                    f"A stage cannot change '{attribute}' of {component}: all stages "
                    "have the same layout."
                )
                raise ValueError(msg)
            found.add((component, attribute))
    return found


def apply_inputs(n: pypsa.Network, inputs: Patch) -> None:
    """Set inputs, in place."""
    attributes_of(n, inputs)
    for component, entries in inputs.items():
        for attribute, value in entries.items():
            for names, one in _by_name(n, component, attribute, value):
                _set(n, component, attribute, names, one)


def apply_scale(n: pypsa.Network, scale: Patch) -> None:
    """Multiply inputs, constants and series alike, in place."""
    attributes_of(n, scale)
    for component, entries in scale.items():
        c = n.components[component]
        for attribute, value in entries.items():
            if c.defaults.typ[attribute] is not float:
                msg = f"'{attribute}' of {component} is no number to scale."
                raise ValueError(msg)
            for names, factor in _by_name(n, component, attribute, value):
                if not _is_number(factor):
                    msg = f"The factor of '{attribute}' of {component} is no number."
                    raise ValueError(msg)
                rows = _rows(c.static.index, names)
                c.static.loc[rows, attribute] *= float(factor)
                if attribute in c.dynamic:
                    series = c.dynamic[attribute]
                    columns = _rows(series.columns, names)
                    changed = series.copy()
                    changed[columns] = series[columns] * float(factor)
                    c.dynamic[attribute] = changed


def _is_number(value: Any) -> bool:
    is_real = isinstance(value, Real) and not isinstance(value, bool)
    return is_real and not np.isnan(float(value))


def _by_name(
    n: pypsa.Network, component: str, attribute: str, value: Any
) -> list[tuple[list[str], Any]]:
    """List which assets get which value."""
    known = list(n.components[component].names)
    if isinstance(value, pd.DataFrame):
        value = {name: value[name].tolist() for name in value}
    elif isinstance(value, pd.Series):
        value = value.to_dict()
    if not isinstance(value, Mapping):
        return [(known, value)] if known else []
    if missing := sorted(set(value).difference(known)):
        msg = f"There is no {component} {', '.join(map(repr, missing))}."
        raise ValueError(msg)
    # Those with the same constant at once, because there can be thousands.
    constants: dict[Any, list[str]] = {}
    found: list[tuple[list[str], Any]] = []
    for name, one in value.items():
        if isinstance(one, list | tuple | np.ndarray):
            found.append(([name], one))
        else:
            constants.setdefault((type(one), one), []).append(name)
    return found + [(names, one) for (_, one), names in constants.items()]


def _set(
    n: pypsa.Network, component: str, attribute: str, names: list[str], value: Any
) -> None:
    c = n.components[component]
    rows = _rows(c.static.index, names)
    is_series = isinstance(value, list | tuple | np.ndarray)
    if is_series and attribute not in c.dynamic:
        msg = f"'{attribute}' of {component} cannot be a time series."
        raise ValueError(msg)
    if is_series:
        if len(value) != len(n.snapshots):
            msg = f"'{attribute}' needs {len(n.snapshots)} values, not {len(value)}."
            raise ValueError(msg)
        series = c.dynamic[attribute].copy()
        for row in rows:
            series[row] = np.asarray(value, dtype=float)
        c.dynamic[attribute] = series
        return
    kind = c.static[attribute].dtype.kind
    if kind == "b" and not isinstance(value, bool):
        msg = f"'{attribute}' of {component} is true or false, not {value!r}."
        raise ValueError(msg)
    if kind in "fi" and not _is_number(value):
        msg = f"'{attribute}' of {component} needs a number, not {value!r}."
        raise ValueError(msg)
    if kind == "i" and int(value) != value:
        msg = f"'{attribute}' of {component} needs a whole number, not {value!r}."
        raise ValueError(msg)
    c.static.loc[rows, attribute] = value
    if attribute in c.dynamic:
        # A series would hide the constant.
        series = c.dynamic[attribute]
        c.dynamic[attribute] = series[series.columns.difference(rows, sort=False)]


def _rows(index: pd.Index, names: list[str]) -> pd.Index:
    return index[index.get_level_values("name").isin(names)]
