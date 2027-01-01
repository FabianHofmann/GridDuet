"""Optimize the dispatch window by window, each from where the one before has ended.

PyPSA does this with `optimize_with_rolling_horizon`, but a window knows nothing of what
comes later. It would empty all storage until its end, and could use a limit for the
whole time, such as CO2, on its own. So a plan comes first: the whole time with few
snapshots. It says how full storage should be at the end of each window, and how much
each one should use of a limit. A window can depart from it, at a price.
"""

import re
from typing import Any

import numpy as np
import pandas as pd
import pypsa
import xarray as xr

from gridduet.core import grouping, parts
from gridduet.core.grid import snapshot_label
from gridduet.core.runs import StepFailed
from gridduet.features.optimization.outcomes import TIGHT, Outcome, as_number

ENERGY_LIMITS = ("primary_energy", "operational_limit")
"""The types of limits that count over time."""
SHARED_OUT = re.compile(
    r"^global_constraints_(upper|lower|equal)$|_e_sum_(min|max)$|^stores_cycles_max$"
)
"""The constraints over the whole time that go on from one window to the next."""
FINE = 3
"""How many times the highest price of the plan it costs to depart from it. It must be
more than any gain from that, but what has no other way out may still do it."""
STORAGE = {
    "stores": ("e", "e_initial", "e_cyclic"),
    "storage_units": (
        "state_of_charge",
        "state_of_charge_initial",
        "cyclic_state_of_charge",
    ),
}


class EnergyLimits:
    """The limits for the whole time, and what the windows so far have used of them."""

    def __init__(
        self, n: pypsa.Network, snapshots: pd.Index, start: dict[str, pd.Series]
    ) -> None:
        """`start` is what each storage holds before the first window."""
        self.n, self.snapshots, self.start = n, snapshots, start
        table = n.c.global_constraints.static
        is_energy = table["type"].isin(ENERGY_LIMITS)
        self.constants = table.loc[is_energy, "constant"].astype(float)

    def used(self, end: int) -> pd.Series:
        """What the windows have used in the first `end` snapshots, as PyPSA counts."""
        found = pd.Series(0.0, self.constants.index)
        if not end or found.empty:
            return found
        n, done = self.n, self.snapshots[:end]
        hours = n.snapshot_weightings.generators[done].to_numpy(float)
        kinds = n.c.global_constraints.static
        made = n.c.generators.dynamic["p"].loc[done]
        efficiency = n.get_switchable_as_dense("Generator", "efficiency", list(done))
        efficiency = efficiency[made.columns]
        fuel = pd.Series(hours @ (made / efficiency).to_numpy(), made.columns)
        power = pd.Series(hours @ made.to_numpy(), made.columns)
        taken = {name: self._taken(name, done) for name in STORAGE}
        for name in found.index:
            attribute = kinds.at[name, "carrier_attribute"]
            is_primary = kinds.at[name, "type"] == "primary_energy"
            energy = {"generators": fuel if is_primary else power, **taken}
            for plural, amounts in energy.items():
                carriers = n.c[plural].static["carrier"].reindex(amounts.index)
                if is_primary:
                    factors = carriers.map(n.c.carriers.static[attribute]).fillna(0.0)
                else:
                    factors = (carriers == attribute).astype(float)
                found[name] += float((amounts * factors).sum())
        return found

    def _taken(self, plural: str, done: pd.Index) -> pd.Series:
        """The energy that left each storage, with what flowed into it."""
        n, c = self.n, self.n.c[plural]
        levels = c.dynamic[STORAGE[plural][0]]
        if levels.empty:
            return pd.Series(dtype=float)
        found = self.start[plural] - levels.loc[done[-1]]
        if "inflow" in c.static:
            hours = n.snapshot_weightings.stores[done].to_numpy(float)
            inflow = n.get_switchable_as_dense(c.name, "inflow", list(done))
            found = found + pd.Series(hours @ inflow.to_numpy(), inflow.columns)
            spill = c.dynamic["spill"]
            if not spill.empty:
                lost = spill.loc[done].fillna(0.0)
                lost_energy = pd.Series(hours @ lost.to_numpy(), lost.columns)
                found = found.sub(lost_energy, fill_value=0.0)
        return found.fillna(0.0)

    def outcomes(self) -> list[Outcome]:
        used = self.used(len(self.snapshots))
        found: list[Outcome] = []
        for key, allowed in self.constants.items():
            name = str(key)
            sense = str(self.n.c.global_constraints.static.at[name, "sense"])
            gap = abs(used[name] - allowed) / max(abs(allowed), abs(used[name]), 1.0)
            found.append(
                {
                    "name": name,
                    "key": None,
                    "places": 1,
                    "binding": int(gap < TIGHT),
                    "sense": "==" if sense == "=" else sense,
                    "used": as_number(used[name]),
                    "allowed": as_number(allowed),
                    "at": "",
                }
            )
        return found


def not_fixed(n: pypsa.Network) -> list[str]:
    """What can still expand. A window would choose its size for itself only."""
    found = []
    for c in n.components:
        if c.static.empty or c.name == "SubNetwork":
            continue
        extendable = [a for a in c.static if str(a).endswith("_nom_extendable")]
        for attr in extendable:
            fixed = str(attr).replace("_extendable", "_set")
            is_open = c.static[attr].astype(bool) & c.static["active"].astype(bool)
            if fixed in c.static:
                is_open &= c.static[fixed].isna()
            found += [str(name) for name in c.static.index[is_open]]
    return found


def require_fixed(n: pypsa.Network) -> None:
    if names := not_fixed(n):
        some = f"'{names[0]}'" + (f" and {len(names) - 1} more" * (len(names) > 1))
        raise StepFailed(
            f"A rolling horizon needs capacities that are fixed, but {some} can "
            "still expand. Choose the capacities first, for example with grouped "
            "hours, and keep them in a second stage of a workflow."
        )


TOO_SMALL = (
    " It can also lack capacity, above all if grouped hours have chosen it. Then allow "
    "unmet demand, with an expensive generator at each bus with a load, or group into "
    "more segments."
)


def count_windows(snapshots: int, horizon: int, overlap: int) -> int:
    if horizon >= snapshots:
        return 1
    return len(range(0, snapshots, horizon - overlap))


class Plan:
    """The whole time with few snapshots: as many as a window has, so that it needs no
    more memory, but at least two for each window."""

    def __init__(
        self, n: pypsa.Network, snapshots: pd.Index, horizon: int, overlap: int
    ) -> None:
        self.n, self.snapshots = n, snapshots
        self.part = parts.copy_network(n)
        count = max(horizon, 2 * count_windows(len(snapshots), horizon, overlap))
        size = int(np.ceil(len(snapshots) / count))
        self.groups = grouping.Groups(
            n,
            np.flatnonzero(n.snapshots.isin(snapshots)),
            np.arange(0, len(snapshots), size),
        )

    def solve(self, **arguments: Any) -> None:
        part = self.part
        inputs = grouping.shrink(part, self.groups)
        print("\n--- Plan for the whole time ---", flush=True)
        status, condition = part.optimize(
            **{
                **arguments,
                "linearized_unit_commitment": True,
                "extra_functionality": lambda n, _: refuse_sums_over_time(n),
            }
        )
        if status != "ok":
            raise StepFailed(
                f"No solution: {condition}. The plan for the whole time, which comes "
                "before the windows, has none."
            )
        assert part.objective is not None
        # What belongs to no time, such as the cost of fixed capacities.
        self.fixed_cost = float(part.objective) - running_cost(part, part.snapshots)
        prices = part.c.buses.dynamic["marginal_price"]
        # What a stored MWh is worth in the objective, where a snapshot can stand for
        # more hours than storage has to fill.
        weights = part.snapshot_weightings
        worth = (weights["objective"] / weights["stores"]).where(weights["stores"] > 0)
        self.highest_prices = prices.abs().mul(worth, axis=0).max().fillna(0.0)
        grouping.expand(part, inputs, self.groups)
        self.is_cyclic = {
            plural: part.c[plural].static[cyclic].astype(bool)
            for plural, (_, _, cyclic) in STORAGE.items()
        }
        self.dearest = self._dearest()
        self.start = {
            plural: self._start(plural, initial, cyclic)
            for plural, (_, initial, cyclic) in STORAGE.items()
        }
        self.limits = EnergyLimits(part, self.snapshots, self.start)

    def _dearest(self) -> float:
        """What a stored MWh can save at most, for example of unmet demand."""
        part = self.part
        weights = part.snapshot_weightings
        worth = (weights["objective"] / weights["stores"]).where(weights["stores"] > 0)
        costs = [
            part.get_switchable_as_dense(c.name, "marginal_cost").to_numpy(float)
            for c in part.components
            if "marginal_cost" in c.static and not c.static.empty
        ]
        highest = max((float(np.nanmax(np.abs(one))) for one in costs), default=0.0)
        return highest * float(worth.max())

    def missing(self, n: pypsa.Network) -> float:
        """What cyclic storage holds less at the end than it had to."""
        found = 0.0
        for plural, (level, _, _) in STORAGE.items():
            ends = n.c[plural].dynamic[level]
            planned = self.part.c[plural].dynamic[level]
            if ends.empty or planned.empty:
                continue
            names = self.is_cyclic[plural].index[self.is_cyclic[plural]]
            last = self.snapshots[-1]
            short = planned.loc[last].reindex(names) - ends.loc[last].reindex(names)
            found += float(short.clip(lower=0).sum())
        return found

    def _start(self, plural: str, initial: str, cyclic: str) -> pd.Series:
        """A cycle can start at any level, and the plan has chosen one."""
        static = self.part.c[plural].static
        levels = self.part.c[plural].dynamic[STORAGE[plural][0]]
        given = static[initial].astype(float)
        if levels.empty:
            return given
        ends = levels.loc[self.snapshots[-1]].reindex(static.index)
        # A cycle loses energy in its first snapshot too, unlike a given start.
        first = self.snapshots[:1]
        loss = self.n.get_switchable_as_dense(
            self.part.c[plural].name, "standing_loss", list(first)
        )
        hours = self.n.snapshot_weightings.stores[first].iloc[0]
        ends = ends * (1 - loss.iloc[0].reindex(static.index)) ** hours
        return given.where(~static[cyclic].astype(bool) | ends.isna(), ends)

    def keep_to(self, n: pypsa.Network, start: int, end: int, used: pd.Series) -> None:
        """Hold the window that is about to be solved to the plan."""
        model: Any = n.model
        fines: list[Any] = []
        for plural, (level, _, _) in STORAGE.items():
            planned = self.part.c[plural].dynamic[level]
            key = f"{plural}_{level}"
            if key not in model.variables or planned.empty:
                continue
            levels = model.variables[key].isel(snapshot=-1, drop=True)
            names = pd.Index(levels.indexes["name"])
            target = planned.loc[self.snapshots[end - 1]].reindex(names).fillna(0.0)
            short = model.add_variables(
                lower=0, coords=[names], name=f"plan-{plural}-short"
            )
            model.add_constraints(
                levels + short >= xr.DataArray(target.to_numpy(), {"name": names}),
                name=f"plan-{plural}",
            )
            buses = n.c[plural].static["bus"].reindex(names)
            price = FINE * self.highest_prices.reindex(buses).fillna(0.0).to_numpy()
            if end == len(self.snapshots):
                # What a cycle has borrowed has to be back, or it is free energy. What
                # is no cycle can end at any level.
                is_cycle = n.c[plural].static.index[self.is_cyclic[plural]]
                most = FINE * max(self.dearest, float(self.highest_prices.max()))
                price = np.where(names.isin(is_cycle), most, 0.0)
            fines.append((short * xr.DataArray(price, {"name": names})).sum())
        fines += self._share_limits(model, start, end, used)
        for fine in fines:
            model.objective.expression = model.objective.expression + fine

    def _share_limits(
        self, model: Any, start: int, end: int, used: pd.Series
    ) -> list[Any]:
        limits = self.limits
        if limits.constants.empty:
            return []
        hours = self.n.snapshot_weightings.generators[self.snapshots].to_numpy(float)
        rest = hours[start:].sum()
        share = hours[start:end].sum() / rest if rest else 1.0
        left = limits.constants - used
        planned = limits.used(end) - limits.used(start)
        planned_rest = limits.used(len(self.snapshots)) - limits.used(start)
        # What the plan leaves open, or the windows before have saved, is by hours.
        allowed = planned + (left - planned_rest) * share
        shadow_prices = self.part.c.global_constraints.static["mu"].abs()
        fines = []
        for side in ("upper", "lower", "equal"):
            if (key := f"global_constraints_{side}") not in model.constraints:
                continue
            constraint = model.constraints[key]
            names = pd.Index(constraint.labels.indexes["name"])

            def moved(to: pd.Series, names: pd.Index = names) -> xr.DataArray:
                change = (to - limits.constants).reindex(names).fillna(0.0)
                return xr.DataArray(change.to_numpy(), {"name": names})

            before = constraint.rhs
            price = FINE * shadow_prices.reindex(names).fillna(0.0).to_numpy()
            if side != "upper":
                if end == len(self.snapshots):
                    constraint.update(rhs=before + moved(left))
                    continue
                # The plan only knows means, so a window may not reach its part of it.
                # Without a shadow price, the limit still has to hold in the end.
                price = np.maximum(price, FINE * self.highest_prices.max())
                off = [
                    model.add_variables(lower=0, coords=[names], name=f"plan-{name}")
                    for name in (f"{side}-short", f"{side}-over")
                ][: 1 if side == "lower" else 2]
                lhs = constraint.lhs + off[0]
                if len(off) > 1:
                    lhs = lhs - off[1]
                constraint.update(lhs=lhs, rhs=before + moved(allowed))
                weights = xr.DataArray(price, {"name": names})
                fines += [(one * weights).sum() for one in off]
                continue
            # It may use more than planned, as long as the whole limit has some left.
            constraint.update(rhs=before + moved(left))
            over = model.add_variables(lower=0, coords=[names], name="plan-limits-over")
            model.add_constraints(
                constraint.lhs - over <= before + moved(allowed), name="plan-limits"
            )
            fines.append((over * xr.DataArray(price, {"name": names})).sum())
        return fines


def roll(
    n: pypsa.Network, horizon: int, overlap: int, **arguments: Any
) -> tuple[str, list[Outcome], float]:
    """Solve all windows. Returns how the last one that was no optimum has ended, or
    "optimal", what became of the limits over time, and the energy that cyclic storage
    could not get back until the end."""
    require_fixed(n)
    if (chosen := arguments.pop("snapshots")) is None:
        chosen = n.snapshots
    plan = Plan(n, chosen, horizon, overlap)
    plan.solve(**arguments)
    limits = EnergyLimits(n, chosen, plan.start)
    total = count_windows(len(chosen), horizon, overlap)
    models: list[Any] = []
    conditions: list[str] = []

    def ends_of(i: int) -> tuple[int, int]:
        first = i * (horizon - overlap)
        return first, min(first + horizon, len(chosen))

    def name_of(i: int) -> str:
        first, end = ends_of(i)
        times = f"{snapshot_label(chosen[first])} to {snapshot_label(chosen[end - 1])}"
        return f"indow {i + 1} of {total}, {times}"

    def require_solved() -> None:
        """Of the last one. PyPSA would go on without."""
        if not models:
            return
        condition = str(models[0].termination_condition)
        if models[0].status != "ok":
            too_small = TOO_SMALL if condition == "infeasible" else ""
            raise StepFailed(
                f"No solution in w{name_of(len(conditions))}: {condition}. It starts "
                "from what the windows before have left in the storage and of each "
                f"limit. A longer window or more overlap can help.{too_small}"
            )
        conditions.append(condition)
        models.clear()

    def prepare(n: pypsa.Network, _: pd.Index) -> None:
        require_solved()
        i = len(conditions)
        print(f"\n--- W{name_of(i)} ---", flush=True)
        first, end = ends_of(i)
        plan.keep_to(n, first, end, limits.used(first))
        models.append(n.model)

    before = {
        plural: n.c[plural].static[[initial, cyclic]].copy()
        for plural, (_, initial, cyclic) in STORAGE.items()
    }
    for plural, (_, initial, cyclic) in STORAGE.items():
        n.c[plural].static[initial] = plan.start[plural]
        # A window is no cycle.
        n.c[plural].static[cyclic] = False
    bounds = bound_capacities(n)
    try:
        n.optimize.optimize_with_rolling_horizon(
            snapshots=chosen,
            horizon=horizon,
            overlap=overlap,
            extra_functionality=prepare,
            **arguments,
        )
    except StepFailed:
        raise
    except Exception:
        # Without a solution, what PyPSA does next can fail as well.
        require_solved()
        raise
    finally:
        for plural, columns in before.items():
            n.c[plural].static[columns.columns] = columns
        for name, column in bounds:
            n.c[name].static[column.name] = column
    require_solved()
    # What two windows have solved counts once, and no fine does.
    n._objective = plan.fixed_cost + running_cost(n, chosen)
    table = n.c.global_constraints.static
    if "mu" in table:
        # That of the last window says nothing about the whole time.
        table["mu"] = np.nan
    stopped = [condition for condition in conditions if condition != "optimal"]
    return (stopped or ["optimal"])[-1], limits.outcomes(), plan.missing(n)


def bound_capacities(n: pypsa.Network) -> list[tuple[str, pd.Series]]:
    """Capacities that are set are also the highest ones, which PyPSA needs to know what
    later windows can still add to an `e_sum_min`. Returns the limits as they were."""
    before = []
    for c in n.components:
        for attr in [str(a) for a in c.static if str(a).endswith("_nom_set")]:
            highest = attr.replace("_set", "_max")
            column = c.static[highest].copy()
            before.append((c.name, column))
            c.static[highest] = column.where(np.isfinite(column), c.static[attr])
            c.static[highest] = c.static[highest].fillna(column)
    return before


def refuse_sums_over_time(n: pypsa.Network) -> None:
    """A constraint over the whole time would hold in each window instead."""
    model: Any = n.model
    over_time = [
        variable.range
        for _, variable in model.variables.items()
        if "snapshot" in variable.dims
    ]
    for name, constraint in model.constraints.items():
        if "snapshot" in constraint.dims or SHARED_OUT.search(name):
            continue
        used = constraint.vars.to_numpy()
        if any(((used >= low) & (used < high)).any() for low, high in over_time):
            raise StepFailed(
                f"The constraint '{name}' counts over the whole time, and each window "
                "would start it again. Switch off the rolling horizon or the "
                "constraint. Grouped hours work with it."
            )


def running_cost(n: pypsa.Network, snapshots: pd.Index) -> float:
    part = parts.with_snapshots(n, n.snapshots.isin(snapshots), snapshots)
    return float(part.statistics.opex().sum())
