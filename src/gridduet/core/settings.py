"""The arguments of `n.optimize` that belong to a network.

They change what is optimized, like the custom constraints, so they are inputs: they are
saved with the network, undo takes them back and a change makes the results outdated.
How to solve it, such as the solver and its time limit, is no part of the network.
"""

from typing import Any, Literal, NotRequired, TypedDict, get_type_hints

import numpy as np
import pandas as pd
import pypsa
from pydantic import ConfigDict, TypeAdapter, ValidationError, with_config

from gridduet.core import parts
from gridduet.core.grid import ActionError, to_json

META = "gridduet_optimization"
"""Where a network has what differs from the defaults, in its meta data."""
STRICT = ConfigDict(extra="forbid")

CycleBasis = Literal["bfs-refined", "paton"]


@with_config(STRICT)
class Window(TypedDict):
    """The snapshots to optimize, both ends included. Without one, it is that of all."""

    first: NotRequired[str | None]
    last: NotRequired[str | None]


@with_config(STRICT)
class Losses(TypedDict):
    """How lines and transformers lose energy."""

    mode: Literal["off", "secants", "tangents"]
    segments: NotRequired[int | None]
    """Only of tangents: how many for each branch."""
    max_segments: NotRequired[int | None]
    """Only of secants, like the tolerances."""
    atol: NotRequired[float | None]
    """In MW."""
    rtol: NotRequired[float | None]
    """As a share of the losses."""


class Settings(TypedDict):
    """With the names of PyPSA."""

    snapshots: Window
    transmission_losses: Losses
    linearized_unit_commitment: bool
    committable_big_m: float | Literal["automatic"]
    include_objective_constant: bool
    objective_scaling: float
    cycle_basis_method: CycleBasis
    assign_all_duals: bool
    consistency_check: bool


DEFAULTS: Settings = {
    "snapshots": {},
    "transmission_losses": {"mode": "off"},
    "linearized_unit_commitment": False,
    "committable_big_m": "automatic",
    "include_objective_constant": True,
    "objective_scaling": 1.0,
    "cycle_basis_method": "bfs-refined",
    "assign_all_duals": False,
    "consistency_check": True,
}
"""Those of PyPSA."""
TYPES = {name: TypeAdapter(hint) for name, hint in get_type_hints(Settings).items()}

NAMES = {
    "snapshots": "Snapshots to optimize",
    "transmission_losses": "Transmission losses",
    "linearized_unit_commitment": "Units can be partly on",
    "committable_big_m": "Big-M of units that are on or off",
    "include_objective_constant": "Cost of what exists in the objective",
    "objective_scaling": "Scale of the objective",
    "cycle_basis_method": "Cycle basis",
    "assign_all_duals": "All shadow prices",
    "consistency_check": "Consistency check",
}


def changed(n: pypsa.Network) -> dict[str, Any]:
    """The settings that are not the defaults."""
    found = n.meta.get(META)
    if not isinstance(found, dict):
        return {}
    return {k: found[k] for k in DEFAULTS if k in found and _is_valid(k, found[k])}


def _is_valid(name: str, value: Any) -> bool:
    """A file can come from anywhere."""
    try:
        TYPES[name].validate_python(value, strict=True)
    except ValidationError:
        return False
    return True


def read(n: pypsa.Network) -> Settings:
    return {**DEFAULTS, **changed(n)}  # type: ignore[typeddict-item]


def write(n: pypsa.Network, settings: Settings) -> None:
    own = {k: v for k, v in settings.items() if v != DEFAULTS[k]}  # type: ignore[literal-required]
    # A new dict, because copies of a network may share the old one.
    meta = {k: v for k, v in n.meta.items() if k != META}
    n.meta = {**meta, META: own} if own else meta


def arguments(n: pypsa.Network) -> dict[str, Any]:
    """What to give to `n.optimize`."""
    settings: dict[str, Any] = {**read(n)}
    chosen = window(n)
    settings["snapshots"] = None if chosen is None else n.snapshots[chosen]
    losses = settings["transmission_losses"]
    given = {k: v for k, v in losses.items() if v is not None}
    settings["transmission_losses"] = False if losses["mode"] == "off" else given
    if settings["committable_big_m"] == "automatic":
        settings["committable_big_m"] = None
    return settings


def times(n: pypsa.Network) -> pd.Index:
    """The snapshots of each investment period, or all if there are no periods."""
    index = n.snapshots
    return index.get_level_values(1).unique() if n.has_periods else index


def label(time: Any) -> str:
    return str(to_json(time))


def position(n: pypsa.Network, text: str, is_end: bool) -> int:
    """Where a time is. A day without an hour is all of its hours."""
    index = times(n)
    if isinstance(index, pd.DatetimeIndex):
        if not index.is_monotonic_increasing:
            raise ActionError("The snapshots are not in the order of time.")
        try:
            found = index.slice_indexer(*((None, text) if is_end else (text, None)))
        except (ValueError, KeyError, TypeError):
            raise ActionError(
                f"'{text}' is no time such as 2030-01-31T12:00."
            ) from None
        at = (found.stop - 1) if is_end else found.start
    else:
        labels = [label(time) for time in index]
        if text not in labels:
            raise ActionError(f"There is no snapshot '{text}'.")
        at = labels.index(text)
    if not 0 <= at < len(index):
        ends = f"{label(index[0])} to {label(index[-1])}"
        raise ActionError(f"There are no snapshots at '{text}', only from {ends}.")
    return int(at)


def fit(n: pypsa.Network, given: Window) -> Window:
    """The same with snapshots that the network has, and only the ends it needs."""
    index = times(n)
    first, last = given.get("first"), given.get("last")
    start = position(n, first, False) if first else 0
    end = position(n, last, True) if last else len(index) - 1
    if start > end:
        raise ActionError("The last snapshot to optimize is before the first one.")
    found: Window = {}
    if start > 0:
        found["first"] = label(index[start])
    if end < len(index) - 1:
        found["last"] = label(index[end])
    if n.has_periods:
        chosen = _between(n, index[start : end + 1])
        years = n.snapshots.get_level_values(0)
        empty = [year for year in n.periods if not chosen[years == year].any()]
        if empty:
            raise ActionError(f"That leaves no snapshots in {empty[0]}.")
    return found


def _between(n: pypsa.Network, kept: pd.Index) -> np.ndarray:
    index = n.snapshots.get_level_values(1) if n.has_periods else n.snapshots
    return np.asarray(index.isin(kept))


def window(n: pypsa.Network) -> np.ndarray | None:
    """Which snapshots to optimize, or None for all."""
    given = read(n)["snapshots"]
    if not given:
        return None
    index = times(n)
    first, last = given.get("first"), given.get("last")
    start = position(n, first, False) if first else 0
    end = position(n, last, True) if last else len(index) - 1
    chosen = _between(n, index[start : end + 1])
    return None if chosen.all() else chosen


def solved_window(n: pypsa.Network) -> np.ndarray | None:
    """The same for a solved network. If it does not fit, all have to do."""
    try:
        return window(n)
    except ActionError:
        return None


def optimized(n: pypsa.Network) -> pypsa.Network:
    """Only the snapshots that a solved network was optimized for."""
    chosen = solved_window(n)
    if chosen is None:
        return n
    return parts.with_snapshots(n, chosen, n.snapshots[chosen])


def in_words(name: str, value: Any) -> str:
    if name == "snapshots":
        ends = (("from", value.get("first")), ("to", value.get("last")))
        return " ".join(f"{word} {end}" for word, end in ends if end) or "all"
    if name == "transmission_losses":
        others = [f"{k} {v:g}" for k, v in value.items() if k != "mode" and v]
        return ", ".join([value["mode"], *others])
    if isinstance(value, bool):
        return "yes" if value else "no"
    return f"{value:g}" if isinstance(value, float | int) else str(value)


def changes(old: pypsa.Network, new: pypsa.Network) -> list[str]:
    """What differs, in words."""
    before, after = read(old), read(new)
    return [
        f"{NAMES[name]}: {in_words(name, value)}, instead of "
        f"{in_words(name, before[name])}"  # type: ignore[literal-required]
        for name, value in after.items()
        if value != before[name]  # type: ignore[literal-required]
    ]
