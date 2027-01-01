"""The arguments of `n.optimize` that belong to a network, and two ways to need less
memory: grouped hours and a rolling horizon.

They change what is optimized, like the custom constraints, so they are inputs: they are
saved with the network, undo takes them back and a change makes the results outdated.
How to solve it, such as the solver and its time limit, is no part of the network.
"""

from typing import Any, Literal, NotRequired, TypedDict, get_type_hints

import numpy as np
import pandas as pd
import pypsa
from pydantic import ConfigDict, TypeAdapter, ValidationError, with_config

from gridduet.core import grouping, parts
from gridduet.core.grid import ActionError, to_json

META = "gridduet_optimization"
"""Where a network has what differs from the defaults, in its meta data."""
STRICT = ConfigDict(extra="forbid")

DEFAULT_HOURS = 3
DEFAULT_SEGMENTS = 1500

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


@with_config(STRICT)
class GroupedHours(TypedDict):
    """How neighbouring snapshots are taken together, to have fewer to optimize."""

    mode: Literal["off", "hours", "segments"]
    hours: NotRequired[int | None]
    """Only of hours: the length of each group."""
    segments: NotRequired[int | None]
    """Only of segments: how many, in each investment period."""


@with_config(STRICT)
class Horizon(TypedDict):
    """Windows that are optimized one after the other. Without it, all is at once."""

    horizon: NotRequired[int | None]
    """How many snapshots each window has, after they are grouped."""
    overlap: NotRequired[int | None]
    """How many of them the next window solves again."""


class Settings(TypedDict):
    """With the names of PyPSA."""

    snapshots: Window
    grouped_hours: GroupedHours
    rolling_horizon: Horizon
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
    "grouped_hours": {"mode": "off"},
    "rolling_horizon": {},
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
TIME = ("snapshots", "grouped_hours")
"""Those that decide what a run sees of the time series."""
TYPES = {name: TypeAdapter(hint) for name, hint in get_type_hints(Settings).items()}

NAMES = {
    "snapshots": "Snapshots to optimize",
    "grouped_hours": "Grouped hours",
    "rolling_horizon": "Rolling horizon",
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
    return {k: found[k] for k in DEFAULTS if k in found and is_valid(k, found[k])}


def is_valid(name: str, value: Any) -> bool:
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
    """What to give to `n.optimize`. The groups and windows are no part of it."""
    settings: dict[str, Any] = {**read(n)}
    del settings["grouped_hours"], settings["rolling_horizon"]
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


def groups(n: pypsa.Network) -> grouping.Groups | None:
    """The snapshots that a run takes together, or None if each is on its own."""
    given = read(n)["grouped_hours"]
    if given["mode"] == "off":
        return None
    check_grouping(given)
    hours, segments = given.get("hours"), given.get("segments")
    if given["mode"] == "hours":
        return grouping.groups_of(n, window(n), hours=hours or DEFAULT_HOURS)
    return grouping.groups_of(n, window(n), segments=segments or DEFAULT_SEGMENTS)


def count_groups(n: pypsa.Network) -> int:
    """How many snapshots a run has. This does not look for the segments."""
    given, chosen = read(n)["grouped_hours"], window(n)
    check_grouping(given)
    rows = np.arange(len(n.snapshots)) if chosen is None else np.flatnonzero(chosen)
    if given["mode"] == "hours":
        return grouping.count_blocks(n, chosen, given.get("hours") or DEFAULT_HOURS)
    if given["mode"] == "segments":
        most = given.get("segments") or DEFAULT_SEGMENTS
        return sum(min(most, len(part)) for part in grouping.periods_of(n, rows))
    return len(rows)


def windows(n: pypsa.Network) -> tuple[int, int] | None:
    """The length of each window and what it shares with the next one, or None."""
    given = read(n)["rolling_horizon"]
    check_horizon(n, given)
    horizon = given.get("horizon")
    return None if horizon is None else (horizon, given.get("overlap") or 0)


def check_grouping(given: GroupedHours) -> None:
    for name in ("hours", "segments"):
        value = given.get(name)
        if value is not None and name != given["mode"]:
            raise ActionError(f"{name} do not belong to {given['mode']}.")
        if value is not None and value < 1:  # type: ignore[operator]
            raise ActionError(f"'{name}' must be at least 1.")


def check_horizon(n: pypsa.Network, given: Horizon) -> None:
    horizon, overlap = given.get("horizon"), given.get("overlap") or 0
    if horizon is None:
        if overlap:
            raise ActionError("Give the `horizon` of the windows that overlap.")
        return
    if horizon < 1:
        raise ActionError("'horizon' must be at least 1.")
    if not 0 <= overlap < horizon:
        raise ActionError("'overlap' must be at least 0 and less than 'horizon'.")
    if n.has_scenarios or n.has_periods:
        what = "scenarios" if n.has_scenarios else "investment periods"
        raise ActionError(f"A rolling horizon does not work with {what}.")


def require_valid(n: pypsa.Network) -> None:
    """Say what does not fit the network, before anything runs."""
    count_groups(n)
    windows(n)


def is_as_solved(n: pypsa.Network) -> bool:
    """Whether all snapshots were optimized, each on its own."""
    chosen = solved_window(n)
    return chosen is None and grouping.solved_groups(n, None) is None


def optimized(n: pypsa.Network) -> pypsa.Network:
    """The snapshots of a solved network as they were optimized: only those that were
    chosen, and one for each group."""
    chosen = solved_window(n)
    if (found := grouping.solved_groups(n, chosen)) is not None:
        return grouping.reduced(n, found)
    if chosen is None:
        return n
    return parts.with_snapshots(n, chosen, n.snapshots[chosen])


def in_words(name: str, value: Any) -> str:
    if name == "snapshots":
        ends = (("from", value.get("first")), ("to", value.get("last")))
        return " ".join(f"{word} {end}" for word, end in ends if end) or "all"
    if name == "grouped_hours":
        if value["mode"] == "hours":
            return f"blocks of {value.get('hours') or DEFAULT_HOURS} hours"
        if value["mode"] == "segments":
            return f"{value.get('segments') or DEFAULT_SEGMENTS} segments"
        return "off"
    if name == "rolling_horizon":
        if not value.get("horizon"):
            return "off"
        text = f"windows of {value['horizon']} snapshots"
        overlap = value.get("overlap")
        return f"{text} that overlap by {overlap}" if overlap else text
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
