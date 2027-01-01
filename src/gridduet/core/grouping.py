"""Group neighbouring snapshots, so that a year has fewer of them to optimize.

A network is optimized with one snapshot for each group, and its results are then given
to all snapshots of the group, because a file has one value for each. `reduced` takes
them together again for the views, so that these show what was optimized.
"""

import heapq
from typing import Any, cast

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import parts
from gridduet.core.grid import ActionError

META = "gridduet_groups"
"""Where a network with results keeps how many snapshots each group has."""
LEVELS = {"e", "state_of_charge", "e_set", "state_of_charge_set"}
"""What holds at the end of a snapshot, and so at the end of its group."""
EVENTS = {"start_up", "shut_down", "ramp_up", "ramp_down", "maintenance_start"}
"""What happens once, at the start of its group."""
NARROWEST = {"e_max_pu": np.minimum, "e_min_pu": np.maximum}
"""A level has to fit into the limits of all snapshots of its group."""
RAMPS = (
    "ramp_limit_up",
    "ramp_limit_down",
    "ramp_limit_start_up",
    "ramp_limit_shut_down",
)
COUNTED = ("min_up_time", "min_down_time", "up_time_before", "down_time_before")
"""Given as a number of snapshots."""


class Groups:
    """Of the snapshots at the positions `rows`. Each one starts at one of `first`,
    which counts within `rows`."""

    def __init__(self, n: pypsa.Network, rows: np.ndarray, first: np.ndarray) -> None:
        self.rows, self.first = rows, first
        self.sizes = np.diff(first, append=len(rows))
        self.of_row = np.repeat(np.arange(len(first)), self.sizes)
        weights = n.snapshot_weightings.iloc[rows]
        self.weights = {str(k): v.to_numpy(float) for k, v in weights.items()}
        self.snapshots = n.snapshots[rows[first]]

    def sum(self, values: np.ndarray) -> np.ndarray:
        return np.add.reduceat(values, self.first, axis=0)

    def mean(self, values: np.ndarray) -> np.ndarray:
        """By hours, and without gaps. Without any hours, all count the same."""
        hours = self.weights["generators"]
        hours = np.where(self.sum(hours)[self.of_row] > 0, hours, 1.0)[:, None]
        is_known = ~np.isnan(values)
        total = self.sum(np.where(is_known, values, 0.0) * hours)
        with np.errstate(invalid="ignore", divide="ignore"):
            return total / self.sum(is_known * hours)

    def take_together(self, attr: str, values: np.ndarray) -> np.ndarray:
        if attr in LEVELS:
            # One can be given for some snapshots only. It counts for its group.
            known = pd.DataFrame(values).groupby(self.of_row).ffill().to_numpy()
            return known[self.first + self.sizes - 1]
        if attr in NARROWEST:
            return NARROWEST[attr].reduceat(values, self.first, axis=0)
        if is_shared(attr):
            return self.sum(values)
        if attr in EVENTS:
            return values[self.first]
        return self.mean(values)

    def spread(self, attr: str, values: np.ndarray) -> np.ndarray:
        """The other way round, for results."""
        found = values[self.of_row]
        if attr in LEVELS:
            return self._rising(values)
        if is_shared(attr):
            return found * self._share("objective")[:, None]
        if attr in EVENTS:
            is_first = np.zeros(len(self.rows), bool)
            is_first[self.first] = True
            return np.where(is_first[:, None], found, 0.0)
        return found

    def _share(self, weight: str) -> np.ndarray:
        """Of each snapshot in the hours of its group."""
        hours = self.weights[weight]
        total = self.sum(hours)[self.of_row]
        alike = 1 / self.sizes[self.of_row]
        return np.divide(hours, total, out=alike, where=total > 0)

    def _rising(self, levels: np.ndarray) -> np.ndarray:
        """In a straight line from the end of the group before."""
        share = self._share("stores")
        passed = np.cumsum(share) - self.of_row
        before = np.vstack([levels[:1], levels[:-1]])
        if isinstance(self.snapshots, pd.MultiIndex):
            years = self.snapshots.get_level_values(0).to_numpy()
            opens = np.append(True, years[1:] != years[:-1])
            before[opens] = levels[opens]
        before, end = before[self.of_row], levels[self.of_row]
        return end - (end - before) * np.clip(1 - passed, 0, 1)[:, None]


def is_shared(attr: str) -> bool:
    """A shadow price for the hours of a snapshot. Stored energy has one for 1 MWh."""
    return attr.startswith("mu_") and attr != "mu_energy_balance"


def groups_of(
    n: pypsa.Network,
    chosen: np.ndarray | None,
    hours: int | None = None,
    segments: int | None = None,
) -> Groups:
    """Blocks of some hours, or so many segments in each investment period."""
    rows = np.arange(len(n.snapshots)) if chosen is None else np.flatnonzero(chosen)
    first = []
    for part in periods_of(n, rows):
        found = (
            blocks(n, rows[part], hours)
            if hours is not None
            else segment(series_of(n, rows[part]), segments or 1)
        )
        first.append(part[found])
    return Groups(n, rows, np.concatenate(first))


def periods_of(n: pypsa.Network, rows: np.ndarray) -> list[np.ndarray]:
    """Positions in `rows`, as no group belongs to two investment periods."""
    if not n.has_periods:
        return [np.arange(len(rows))]
    years = n.snapshots.get_level_values(0)[rows]
    return [np.flatnonzero(years == year) for year in years.unique()]


def count_blocks(n: pypsa.Network, chosen: np.ndarray | None, hours: int) -> int:
    rows = np.arange(len(n.snapshots)) if chosen is None else np.flatnonzero(chosen)
    return sum(len(blocks(n, rows[part], hours)) for part in periods_of(n, rows))


def blocks(n: pypsa.Network, rows: np.ndarray, hours: int) -> np.ndarray:
    """Where each block starts. They follow the clock, so a gap in time ends one."""
    index = n.snapshots.get_level_values(-1) if n.has_periods else n.snapshots
    if not isinstance(index, pd.DatetimeIndex):
        raise ActionError(
            "The snapshots have no times, so they have no hours to group. Group them "
            "into segments instead."
        )
    times = index[rows]
    if not times.is_monotonic_increasing:
        raise ActionError("The snapshots are not in the order of time.")
    block = (times - times[0].normalize()) // pd.Timedelta(hours=hours)
    return np.flatnonzero(np.append(True, np.diff(block.to_numpy()) != 0))


def series_of(n: pypsa.Network, rows: np.ndarray) -> np.ndarray:
    """All inputs that change over time, one column for each, from 0 to 1."""
    found = [np.zeros((len(rows), 0), np.float32)]
    for c in n.components:
        for attr, series in c.dynamic.items():
            is_input = str(c.defaults.status.get(attr, "")).startswith("Input")
            # PyPSA leaves it out as well: it is for when a car has to be charged.
            if not is_input or attr == "e_min_pu" or series.empty:
                continue
            values = np.nan_to_num(series.to_numpy(float)[rows])
            low, high = values.min(axis=0), values.max(axis=0)
            varies = high > low
            scaled = (values[:, varies] - low[varies]) / (high - low)[varies]
            found.append(scaled.astype(np.float32))
    return np.hstack(found)


def segment(values: np.ndarray, count: int) -> np.ndarray:
    """Where each of `count` segments starts, which fit the values best.

    It merges the two neighbours that differ least until so many are left, by Ward's
    method, as the package tsam does for PyPSA.
    """
    total = len(values)
    means = values.copy()
    sizes = np.ones(total)
    after, before = np.arange(1, total + 1), np.arange(-1, total - 1)
    version = np.zeros(total, int)

    def cost(i: int, j: int) -> float:
        apart = means[i] - means[j]
        return float(sizes[i] * sizes[j] / (sizes[i] + sizes[j]) * (apart @ apart))

    heap = [(cost(i, i + 1), i, i + 1, 0, 0) for i in range(total - 1)]
    heapq.heapify(heap)
    is_start = np.ones(total, bool)
    left = total
    while left > max(count, 1):
        _, i, j, version_i, version_j = heapq.heappop(heap)
        if not is_start[i] or not is_start[j]:
            continue
        if version[i] != version_i or version[j] != version_j:
            continue
        both = sizes[i] + sizes[j]
        means[i] += (means[j] - means[i]) * (sizes[j] / both)
        sizes[i], is_start[j], after[i] = both, False, after[j]
        version[i] += 1
        left -= 1
        if (k := int(after[i])) < total:
            before[k] = i
            heapq.heappush(heap, (cost(i, k), i, k, version[i], version[k]))
        if (h := int(before[i])) >= 0:
            heapq.heappush(heap, (cost(h, i), h, i, version[h], version[i]))
    return np.flatnonzero(is_start)


def reduced(n: pypsa.Network, groups: Groups) -> pypsa.Network:
    """A copy with one snapshot for each group, inputs and results alike."""
    part = parts.copy_network(n)
    _shrink(part, n, groups)
    return part


def shrink(n: pypsa.Network, groups: Groups) -> pypsa.Network:
    """Leave one snapshot for each group. Returns the inputs as they were.

    What PyPSA counts in snapshots then fits to their new length.
    """
    inputs = parts.copy_network(n)
    _shrink(n, inputs, groups)
    # From the middle of one group to that of the next.
    steps = (groups.sizes + np.append(groups.sizes[:1], groups.sizes[:-1])) / 2
    for c in n.components:
        if c.static.empty:
            continue
        ramps = [attr for attr in RAMPS if attr in c.static]
        if ramps:
            # A link that runs both ways can change by twice its capacity.
            highest = n.get_switchable_as_dense(c.name, "p_max_pu").max()
            lowest = n.get_switchable_as_dense(c.name, "p_min_pu").min()
            span = (highest - lowest).clip(lower=1.0)
        for attr in ramps:
            limits = n.get_switchable_as_dense(c.name, attr)
            is_limited = (limits < span).any()
            limits = limits.loc[:, is_limited].mul(steps, axis=0)
            of_start = attr.endswith(("start_up", "shut_down"))
            c.dynamic[attr] = limits.clip(upper=1.0) if of_start else limits
            c.static[attr] = np.nan
        for attr in (attr for attr in COUNTED if attr in c.static):
            many = np.ceil(c.static[attr] / groups.sizes.mean() - 1e-9)
            c.static[attr] = many.astype(c.static[attr].dtype)
    return inputs


def expand(n: pypsa.Network, inputs: pypsa.Network, groups: Groups) -> None:
    """Give the results to all snapshots again, and take back what `shrink` did."""
    # It is about the groups, and takes much memory.
    n._model = None
    found = {c.name: dict(c.dynamic) for c in n.components}
    of_groups = {g.name: dict(g.dynamic) for g in n.groups._user_groups()}
    n.set_snapshots(cast(Any, inputs.snapshots))
    n.snapshot_weightings = inputs.snapshot_weightings
    for c in n.components:
        own = inputs.c[c.name]
        for attr in (*RAMPS, *COUNTED):
            if attr in own.static:
                c.static[attr] = own.static[attr]
        for attr, series in found[c.name].items():
            if str(c.defaults.status.get(attr, "")).startswith("Output"):
                c.dynamic[attr] = _spread(series, inputs, groups, attr)
            elif attr in own.dynamic:
                c.dynamic[attr] = own.dynamic[attr]
    for name, tables in of_groups.items():
        group, before = n.groups._user_group(name), inputs.groups._user_group(name)
        for attr, series in tables.items():
            is_result = is_shared(attr) or attr not in before.dynamic
            group.dynamic[attr] = (
                _spread(series, inputs, groups, attr)
                if is_result
                else before.dynamic[attr]
            )
    n.meta = {**n.meta, META: groups.sizes.tolist()}


def _spread(
    series: pd.DataFrame, n: pypsa.Network, groups: Groups, attr: str
) -> pd.DataFrame:
    found = np.full((len(n.snapshots), len(series.columns)), np.nan)
    if len(series.columns):
        found[groups.rows] = groups.spread(attr, series.to_numpy(float))
    return pd.DataFrame(found, n.snapshots, series.columns)


def _shrink(part: pypsa.Network, n: pypsa.Network, groups: Groups) -> None:
    """Change `part`, which is a copy of `n`."""

    def resized(attr: str, series: pd.DataFrame) -> pd.DataFrame:
        if not len(series.columns):
            return pd.DataFrame(index=part.snapshots, columns=series.columns)
        values = groups.take_together(attr, series.to_numpy(float)[groups.rows])
        return pd.DataFrame(values, part.snapshots, series.columns)

    part.set_snapshots(cast(Any, groups.snapshots))
    weightings = {k: groups.sum(v) for k, v in groups.weights.items()}
    part.snapshot_weightings = pd.DataFrame(weightings, part.snapshots)
    for c in n.components:
        for attr, series in c.dynamic.items():
            part.c[c.name].dynamic[attr] = resized(attr, series)
    for group in n.groups._user_groups():
        for attr, series in group.dynamic.items():
            part.groups._user_group(group.name).dynamic[attr] = resized(attr, series)


def forget(n: pypsa.Network) -> None:
    """Before other results come."""
    n.meta = {k: v for k, v in n.meta.items() if k != META}


def solved_groups(n: pypsa.Network, chosen: np.ndarray | None) -> Groups | None:
    """Those that a network with results was optimized with. A file can come from
    anywhere, so what does not fit is no group."""
    sizes = n.meta.get(META) if n.is_solved else None
    if not isinstance(sizes, list) or not sizes:
        return None
    if not all(type(size) is int and size > 0 for size in sizes):
        return None
    rows = np.arange(len(n.snapshots)) if chosen is None else np.flatnonzero(chosen)
    if sum(sizes) != len(rows):
        return None
    return Groups(n, rows, np.cumsum([0, *sizes[:-1]]))
