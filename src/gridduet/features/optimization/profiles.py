"""What grouped hours do to demand, wind and sun, before anything is optimized."""

from typing import Any, TypedDict

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import settings, technology
from gridduet.core.grid import snapshot_label

SHOWN = pd.Timedelta(days=7)
"""How much time is shown in detail. In a year, no one can see an hour."""
MOST = 168
"""The same for snapshots that are no times."""


class Ends(TypedDict):
    lowest: float
    highest: float


class Profile(TypedDict):
    """In % of its highest value before grouping."""

    name: str
    color: str
    before: list[float]
    after: list[float] | None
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


def read_profiles(n: pypsa.Network) -> Profiles:
    window = settings.window(n)
    rows = np.arange(len(n.snapshots)) if window is None else np.flatnonzero(window)
    groups = settings.groups(n)
    hours = n.snapshot_weightings.generators.to_numpy(float)[rows]
    count = len(rows) if groups is None else len(groups.first)
    found = series_of(n)
    shown = around_highest(n, rows, found[0][2][rows] if found else None)
    profiles: list[Profile] = []
    for name, color, values in found:
        before = values[rows]
        before = before / before.max() * 100 if before.max() > 0 else before
        after = None
        if groups is not None:
            after = groups.mean(before[:, None])[groups.of_row, 0]
        profiles.append(
            {
                "name": name,
                "color": color,
                "before": rounded(before[shown]),
                "after": None if after is None else rounded(after[shown]),
                "ends_before": ends_of(before),
                "ends_after": None if after is None else ends_of(after),
            }
        )
    return {
        "snapshots": [snapshot_label(x) for x in n.snapshots[rows[shown]]],
        "is_part": len(shown) < len(rows),
        "mean_hours": round(float(hours.sum()) / count, 2),
        "profiles": profiles,
    }


def rounded(values: np.ndarray) -> list[float]:
    return [float(value) for value in values.round(2)]


def ends_of(values: np.ndarray) -> Ends:
    low, high = rounded(np.array([values.min(), values.max()]))
    return {"lowest": low, "highest": high}


def series_of(n: pypsa.Network) -> list[tuple[str, str, np.ndarray]]:
    """Demand of the energy carrier that needs most, and what wind and sun offer. Each
    wind and solar farm counts the same, as its size may not be known yet."""
    found = []
    loads = n.c.loads.static
    if not loads.empty:
        demand = -n.get_switchable_as_dense("Load", "p_set") * loads["sign"]
        demand = demand.loc[:, loads["active"].astype(bool)]
        # With scenarios, all of them count together, as a run groups them alike.
        buses = n.c.buses.static["carrier"]
        names = loads["bus"]
        if n.has_scenarios:
            buses = buses[~buses.index.get_level_values("name").duplicated()]
            buses = buses.droplevel("scenario")
        carriers = names.map(buses).reindex(demand.columns).fillna("").to_numpy()
        totals = demand.T.groupby(carriers).sum()
        if not totals.empty and totals.sum(axis=1).max() > 0:
            carrier = totals.sum(axis=1).idxmax()
            name = f"Demand of {carrier}" if len(totals) > 1 and carrier else "Demand"
            values = totals.T[carrier].to_numpy(float)
            found.append((name, "#5b6b7a", values))
    plants = n.c.generators
    offered = plants.dynamic["p_max_pu"]
    kinds = plants.static["carrier"].reindex(offered.columns).astype(str)
    pictures = kinds.map(lambda carrier: technology.find(carrier, "picture"))
    for picture, name in (("wind", "Wind"), ("sun", "Sun")):
        own = offered.loc[:, list(pictures == picture)]
        if len(own.columns):
            color = str(
                technology.find("wind" if picture == "wind" else "solar", "color")
            )
            found.append((name, color, own.mean(axis=1).to_numpy(float)))
    return found


def around_highest(
    n: pypsa.Network, rows: np.ndarray, values: np.ndarray | None
) -> np.ndarray:
    """Positions in `rows`: a week around the highest value, in one period."""
    at = 0 if values is None else int(values.argmax())
    near = np.ones(len(rows), bool)
    if n.has_periods:
        years = n.snapshots.get_level_values(0)[rows]
        near = np.asarray(years == years[at])
    index = (n.snapshots.get_level_values(-1) if n.has_periods else n.snapshots)[rows]
    positions = np.flatnonzero(near)
    if isinstance(index, pd.DatetimeIndex):
        times = index[positions]
        last = times[-1] - SHOWN
        day: Any = index[at]
        start: Any = max(min(day.normalize() - SHOWN // 2, last), times[0])
        return positions[(times >= start) & (times < start + SHOWN)]
    start = max(min(at - positions[0] - MOST // 2, len(positions) - MOST), 0)
    return positions[start : start + MOST]
