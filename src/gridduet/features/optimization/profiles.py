"""What grouped hours do to demand, wind and sun, before anything is optimized."""

from typing import Any, NamedTuple, TypedDict

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import settings, technology
from gridduet.core.grid import snapshot_label

SHOWN = pd.Timedelta(days=7)
"""How much time is shown in detail. In a year, no one can see an hour."""
LEAST = 24
"""So many snapshots at least, if they are far apart."""
MOST = 168
"""So many of snapshots that are no times in their order."""


class Ends(TypedDict):
    lowest: float
    highest: float


class Profile(TypedDict):
    """In % of its highest value before grouping."""

    name: str
    color: str
    before: list[float | None]
    """None where the network has a gap."""
    after: list[float | None] | None
    """None if nothing is grouped."""
    ends_before: Ends
    """In all snapshots to optimize, not only in the ones listed."""
    ends_after: Ends | None


class Profiles(TypedDict):
    snapshots: list[str]
    """Those around the highest demand."""
    is_part: bool
    mean_hours: float
    """How many hours a group has on average, or a snapshot if nothing is grouped."""
    profiles: list[Profile]


class Series(NamedTuple):
    name: str
    color: str
    values: np.ndarray
    """One column for each component."""
    is_sum: bool

    def together(self, values: np.ndarray) -> np.ndarray:
        """Of all components, with a gap only where none has a value."""
        known = ~np.isnan(values)
        total = np.where(known, values, 0.0).sum(axis=1)
        count = known.sum(axis=1)
        divided = np.ones(len(count)) if self.is_sum else np.maximum(count, 1)
        return np.where(count > 0, total / divided, np.nan)


def read_profiles(n: pypsa.Network) -> Profiles:
    window = settings.window(n)
    rows = np.arange(len(n.snapshots)) if window is None else np.flatnonzero(window)
    groups = settings.groups(n)
    hours = n.snapshot_weightings.generators.to_numpy(float)[rows]
    count = len(rows) if groups is None else len(groups.first)
    shown: np.ndarray | None = None
    profiles: list[Profile] = []
    for series in series_of(n):
        values = series.values[rows]
        before = series.together(values)
        if np.isnan(before).all():
            continue
        # Of what is never positive here, no percentage says anything.
        if np.nanmax(before) <= 0 and np.nanmin(before) < 0:
            continue
        if shown is None:
            shown = around(n, rows, int(np.nanargmax(before)))
        highest = np.nanmax(before)
        scale = 100 / highest if highest > 0 else 1.0
        after = None
        if groups is not None:
            # Each component on its own, as a run does it. That matters for gaps.
            after = series.together(groups.mean(values))[groups.of_row] * scale
        before = before * scale
        profiles.append(
            {
                "name": series.name,
                "color": series.color,
                "before": listed(before[shown]),
                "after": None if after is None else listed(after[shown]),
                "ends_before": ends_of(before),
                "ends_after": None if after is None else ends_of(after),
            }
        )
    if shown is None:
        shown = around(n, rows, 0)
    return {
        "snapshots": [snapshot_label(x) for x in n.snapshots[rows[shown]]],
        "is_part": len(shown) < len(rows),
        "mean_hours": round(float(hours.sum()) / count, 2),
        "profiles": profiles,
    }


def listed(values: np.ndarray) -> list[float | None]:
    return [None if np.isnan(x) else float(x) for x in values.round(2)]


def ends_of(values: np.ndarray) -> Ends:
    return {
        "lowest": round(float(np.nanmin(values)), 2),
        "highest": round(float(np.nanmax(values)), 2),
    }


def series_of(n: pypsa.Network) -> list[Series]:
    """Demand of the energy carrier that needs most, and what wind and sun offer. Each
    wind and solar farm counts the same, as its size may not be known yet."""
    found = []
    loads = n.c.loads.static
    if not loads.empty:
        demand = -n.get_switchable_as_dense("Load", "p_set") * loads["sign"]
        demand = demand.loc[:, loads["active"].astype(bool)]
        # With scenarios, all of them count together, as a run groups them alike.
        buses = n.c.buses.static["carrier"]
        if n.has_scenarios:
            buses = buses[~buses.index.get_level_values("name").duplicated()]
            buses = buses.droplevel("scenario")
        carriers = loads["bus"].map(buses).reindex(demand.columns).fillna("")
        totals = demand.sum().groupby(carriers.to_numpy()).sum()
        if not totals.empty and totals.max() > 0:
            carrier = totals.idxmax()
            name = f"Demand of {carrier}" if len(totals) > 1 and carrier else "Demand"
            values = demand.loc[:, list(carriers == carrier)].to_numpy(float)
            found.append(Series(name, "#5b6b7a", values, is_sum=True))
    plants = n.c.generators
    offered = plants.dynamic["p_max_pu"]
    is_active = plants.static["active"].reindex(offered.columns).astype(bool)
    offered = offered.loc[:, list(is_active)]
    kinds = plants.static["carrier"].reindex(offered.columns).astype(str)
    pictures = kinds.map(lambda carrier: technology.find(carrier, "picture"))
    for picture, name, like in (("wind", "Wind", "wind"), ("sun", "Sun", "solar")):
        own = offered.loc[:, list(pictures == picture)]
        if len(own.columns):
            color = str(technology.find(like, "color"))
            found.append(Series(name, color, own.to_numpy(float), is_sum=False))
    return found


def around(n: pypsa.Network, rows: np.ndarray, at: int) -> np.ndarray:
    """Positions in `rows`: a week around one of them, in one investment period."""
    positions = np.arange(len(rows))
    index = n.snapshots[rows]
    if n.has_periods:
        years = index.get_level_values(0)
        positions = np.flatnonzero(years == years[at])
        index = index.get_level_values(-1)
    times = index[positions]
    if isinstance(times, pd.DatetimeIndex) and times.is_monotonic_increasing:
        day: Any = index[at]
        # Just after this, a week has the last one, too.
        latest = times[-1] - SHOWN + pd.Timedelta(seconds=1)
        start = max(min(day.normalize() - SHOWN // 2, latest), times[0])
        found = positions[(times >= start) & (times < start + SHOWN)]
        if len(found) >= min(LEAST, len(positions)):
            return found
        return near(positions, at, LEAST)
    return near(positions, at, MOST)


def near(positions: np.ndarray, at: int, count: int) -> np.ndarray:
    middle = int(np.searchsorted(positions, at))
    start = max(min(middle - count // 2, len(positions) - count), 0)
    return positions[start : start + count]
