"""Find what serves one more MWh at one moment. That is what sets a price.

The price at a bus is what one more MWh of demand there would cost. The answer comes
from a small linear problem around the solution: units that run between their limits can
go up and down, those at a limit in one direction only, and full lines carry no more.
It obeys the laws of flow, so it is right in a meshed grid too, where the price at a bus
can lie above that of any unit nearby.

Its costs are the values that the prices of the run imply, so what it finds always adds
up to the price that it explains.
"""

import weakref
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np
import pandas as pd
import pypsa
from scipy.optimize import linprog
from scipy.sparse import coo_array, csr_array, diags_array, hstack

from pypsa_gui.core.catalogue import CATALOGUE
from pypsa_gui.core.grid import components
from pypsa_gui.features.results.tables import output

ONE_PORT = ("Generator", "Store", "StorageUnit")
CONVERTERS = ("Link", "Process")
PASSIVE = ("Line", "Transformer")
STORAGE = ("Store", "StorageUnit")
MOST = 1000.0
"""A single MWh never moves more than this, unless numbers are off."""
LEAST = 1e-3

PENALTY = {"Store": 3.0, "StorageUnit": 3.0}
"""Where several units have the same cost, name one that is no storage, because the
value of what a storage holds comes from others."""
IDLE = 200.0


def tolerance(capacity: Any) -> Any:
    return 1e-4 * np.abs(capacity) + 1e-3


@dataclass(frozen=True)
class Move:
    """A unit that would change its output, for one more MWh."""

    type: str
    name: str
    change: float
    """Of its own power, positive if it runs more."""
    cost: float
    """For each MWh of its own power, with what limits add to it."""

    @property
    def amount(self) -> float:
        return self.change * self.cost


@dataclass(frozen=True)
class Answer:
    moves: list[Move]
    is_less: bool = False
    """No unit can give more, so it says what one MWh less would save."""

    @property
    def cost(self) -> float:
        total = sum(move.amount for move in self.moves)
        return -total if self.is_less else total


@dataclass(frozen=True)
class Wish:
    """Where power would come from, or go to, if nothing on the way was full."""

    cost: float
    moves: list[Move]
    full: list[tuple[str, str]]
    """What is in the way."""


class Units:
    """All that supplies, stores or converts, and the grid between the buses."""

    def __init__(self, n: pypsa.Network) -> None:
        # Not the network itself, or neither of them could be forgotten.
        self._network = weakref.ref(n)
        self.buses = n.c.buses.static.index
        self.prices = output(n, "Bus", "marginal_price")
        parts = [self._one_port(n, t) for t in ONE_PORT]
        parts += [self._converters(n, t) for t in CONVERTERS]
        self.table = pd.concat([part for part in parts if len(part)] or parts[:1])
        self.table = self.table.reset_index(drop=True)

    @property
    def n(self) -> pypsa.Network:
        n = self._network()
        assert n is not None
        return n

    def _frame(self, n: pypsa.Network, type_: str) -> pd.DataFrame:
        c = components(n, type_)
        size = CATALOGUE[type_].capacity
        static = c.static[c.static.active.astype(bool)]
        return pd.DataFrame(
            {
                "type": type_,
                "name": static.index,
                "carrier": static.carrier.to_numpy(),
                "capacity": static[f"{size}_opt"].to_numpy(float),
                "extendable": static[f"{size}_extendable"].to_numpy(bool),
            }
        )

    def _one_port(self, n: pypsa.Network, type_: str) -> pd.DataFrame:
        return self._frame(n, type_)

    def _converters(self, n: pypsa.Network, type_: str) -> pd.DataFrame:
        found = self._frame(n, type_)
        static = components(n, type_).static
        if type_ == "Link" and "delay" in static:
            # What it gives arrives at another time, so it cannot serve this one.
            delays = static.filter(regex=r"^delay\d*$").fillna(0).ne(0).any(axis=1)
            found = found[~delays[found["name"]].to_numpy()]
        return found

    def _value(self, type_: str, attr: str, names: pd.Index, t: int) -> np.ndarray:
        """An input at one moment, if it changes over time or not."""
        c = components(self.n, type_)
        values = c.static[attr].reindex(names)
        if attr in c.dynamic and not c.dynamic[attr].empty:
            now = c.dynamic[attr].iloc[t]
            values = now.reindex(names).fillna(values)
        return values.to_numpy(float)

    @cached_property
    def grid(self) -> pd.DataFrame:
        """Lines and transformers with how well they conduct."""
        found = []
        for type_ in PASSIVE:
            static = components(self.n, type_).static
            static = static[static.active.astype(bool)]
            if static.empty:
                continue
            resists = static.get("x_pu_eff", static.x).astype(float)
            carrier = self.n.buses.carrier.reindex(static.bus0).to_numpy()
            is_dc = pd.Series(carrier == "DC", index=static.index)
            if "r_pu_eff" in static:
                resists = resists.mask(is_dc, static.r_pu_eff.astype(float))
            resists = resists.where(resists != 0, 1e-6)
            found.append(
                pd.DataFrame(
                    {
                        "type": type_,
                        "name": static.index,
                        "bus0": static.bus0.to_numpy(),
                        "bus1": static.bus1.to_numpy(),
                        "conducts": (1 / resists).to_numpy(),
                        "capacity": static.s_nom_opt.to_numpy(float),
                        "extendable": static.s_nom_extendable.to_numpy(bool),
                    }
                )
            )
        if not found:
            texts = pd.DataFrame(columns=["type", "name", "bus0", "bus1"], dtype=object)
            return texts.assign(conducts=1.0, capacity=0.0, extendable=False)
        grid = pd.concat(found, ignore_index=True)
        grid["conducts"] /= grid.conducts.abs().median()
        return grid

    def at(self, t: int) -> "Moment":
        return Moment(self, t)


class Moment:
    """The state of all units at one snapshot."""

    def __init__(self, units: Units, t: int) -> None:
        self.units, self.t = units, t
        self.price = units.prices.iloc[t].to_numpy(float)
        table = units.table
        size = len(table)
        self.power = np.zeros(size)
        self.low = np.zeros(size)
        self.high = np.zeros(size)
        self.cost = np.zeros(size)
        entries: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
        for type_, at in table.groupby("type", sort=False).indices.items():
            entries += self._read(str(type_), np.asarray(at))
        rows, columns, values = (
            np.concatenate([entry[i] for entry in entries]) if entries else np.array([])
            for i in range(3)
        )
        is_known = rows >= 0
        self.gives = csr_array(
            (values[is_known], (rows[is_known], columns[is_known])),
            shape=(len(units.buses), size),
        )
        """What each unit gives to each bus, for each MW of its own power."""
        self.worth = np.asarray(self.gives.T @ np.nan_to_num(self.price))
        """What one MWh of each unit earns at the prices of the run."""
        self.is_storage = table.type.isin(STORAGE).to_numpy()
        near = tolerance(table.capacity.to_numpy())
        self.can_rise = self.power < self.high - near
        self.can_fall = self.power > self.low + near
        self.is_idle = self.is_storage & (np.abs(self.power) <= near)
        self.rent = self.worth - self.cost
        self.rent[self.is_storage] = 0.0

    def _read(
        self, type_: str, at: np.ndarray
    ) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
        units, t = self.units, self.t
        n = units.n
        names = pd.Index(units.table["name"].iloc[at])
        capacity = units.table.capacity.to_numpy()[at]
        c = components(n, type_)
        attr = "p" if type_ != "Link" or not c.dynamic["p"].empty else "p0"
        power = output(n, type_, attr).iloc[t].reindex(names).to_numpy(float)
        value = lambda attr: units._value(type_, attr, names, t)  # noqa: E731
        self.power[at] = np.nan_to_num(power)
        size = capacity
        if type_ == "Store":
            hours = value("max_hours") if "max_hours" in c.static else np.inf
            size = capacity / np.where(np.isnan(hours), np.inf, hours)
            # Without a limit for its power, it can always give and take more.
            is_free = np.asarray(size == 0) & (capacity > 0)
            size = np.where(is_free, np.inf, size)
        with np.errstate(invalid="ignore"):
            self.low[at] = np.nan_to_num(value("p_min_pu") * size, neginf=-np.inf)
            self.high[at] = np.nan_to_num(value("p_max_pu") * size, posinf=np.inf)
        self.cost[at] = value("marginal_cost")
        if "marginal_cost_quadratic" in c.static:
            self.cost[at] += 2 * value("marginal_cost_quadratic") * self.power[at]

        def entry(bus: pd.Series, amount: Any) -> Any:
            rows = units.buses.get_indexer(pd.Index(bus.reindex(names)))
            return rows, at, np.broadcast_to(amount, len(at)).astype(float)

        if type_ in ONE_PORT:
            return [entry(c.static.bus, value("sign") if "sign" in c.static else 1.0)]
        found = []
        for column in c.static.filter(regex=r"^bus\d+$"):
            port = column[3:]
            if type_ == "Process":
                share = value(f"rate{port}")
            elif port == "0":
                share = np.full(len(at), -1.0)
            else:
                share = value(f"efficiency{'' if port == '1' else port}")
            found.append(entry(c.static[column], np.nan_to_num(share)))
        return found

    @cached_property
    def lines(self) -> pd.DataFrame:
        """The grid now, with 1 or -1 where it is full in that direction, else 0."""
        grid, n = self.units.grid, self.units.n
        flow = np.zeros(len(grid))
        limit = np.zeros(len(grid))
        for type_, at in grid.groupby("type").indices.items():
            names = pd.Index(grid["name"].iloc[at])
            now = output(n, str(type_), "p0").iloc[self.t]
            flow[at] = now.reindex(names).to_numpy(float)
            limit[at] = self.units._value(str(type_), "s_max_pu", names, self.t)
        limit = limit * grid.capacity.to_numpy(float)
        is_full = np.abs(flow) >= limit - tolerance(limit)
        return grid.assign(
            flow=flow, limit=limit, full=np.where(is_full, np.sign(flow), 0.0)
        )

    @cached_property
    def _angles(self) -> tuple[csr_array, csr_array]:
        """What voltage angles bring to each bus, and the flow of each line."""
        lines, buses = self.lines, self.units.buses
        count = len(lines)
        ends = [buses.get_indexer(pd.Index(lines[end])) for end in ("bus0", "bus1")]
        each = np.arange(count)
        incidence = csr_array(
            coo_array(
                (
                    np.r_[-np.ones(count), np.ones(count)],
                    (np.concatenate(ends), np.r_[each, each]),
                ),
                shape=(len(buses), count),
            )
        )
        conducts = diags_array(lines.conducts.to_numpy(float))
        flows = csr_array(-(conducts @ incidence.T))
        return csr_array(incidence @ flows), flows

    def one_more(self, demand: np.ndarray) -> Answer | None:
        """Serve one more MWh, shared by the buses as `demand` says."""
        for is_less in (False, True):
            moves = self._solve(-demand if is_less else demand)
            if moves is not None:
                return Answer(moves, is_less)
        return None

    def _solve(self, demand: np.ndarray) -> list[Move] | None:
        table = self.units.table
        scale = 1e-4 * (1 + np.nanmax(np.abs(self.price), initial=0.0))
        penalty = scale * table.type.map(PENALTY).fillna(1.0).to_numpy(float)
        penalty[self.is_idle] = scale * IDLE
        between = self.can_rise & self.can_fall
        # A new unit would have to earn its capacity, too. That is in what it is worth.
        grows = table.extendable.to_numpy() & self.can_fall & ~self.can_rise
        rises = np.where(between | grows, self.worth, np.maximum(self.cost, self.worth))
        falls = np.where(between, self.worth, np.minimum(self.cost, self.worth))
        falls[grows] = self.worth[grows]
        may_rise = self.can_rise | grows
        # What a storage could do at a limit depends on other times.
        only = self.is_storage & ~between
        may_rise, may_fall = may_rise & ~only, self.can_fall & ~only
        lines = self.lines
        full = np.flatnonzero(lines.full)
        push, flows = self._angles
        limited = flows[full] * lines.full.to_numpy()[full][:, None]
        # A line that grows with the optimization can carry more, at a cost.
        added = np.where(lines.extendable.to_numpy(bool)[full], MOST, 0.0)
        toll = self._toll(full)
        count = len(self.units.buses)
        found = linprog(
            np.r_[rises + penalty, -falls + penalty, np.zeros(count), toll + scale],
            A_eq=hstack(
                [self.gives, -self.gives, push, csr_array((count, len(full)))],
                format="csr",
            ),
            b_eq=demand,
            A_ub=hstack(
                [
                    csr_array((len(full), 2 * len(table))),
                    limited,
                    -diags_array(np.ones(len(full))),
                ],
                format="csr",
            )
            if len(full)
            else None,
            b_ub=np.zeros(len(full)) if len(full) else None,
            bounds=np.c_[
                np.r_[
                    np.zeros(2 * len(table)),
                    np.full(count, -np.inf),
                    np.zeros(len(full)),
                ],
                np.r_[
                    np.where(may_rise, MOST, 0.0),
                    np.where(may_fall, MOST, 0.0),
                    np.full(count, np.inf),
                    added,
                ],
            ],
            method="highs",
        )
        if found.x is None:
            return None
        up, down = found.x[: len(table)], found.x[len(table) : 2 * len(table)]
        moves = self._moves(up - down, np.where(up >= down, rises, falls))
        grown = found.x[-len(full) :] if len(full) else np.array([])
        for i in np.flatnonzero(grown > LEAST):
            line = lines.iloc[full[i]]
            moves.append(Move(line.type, line["name"], grown[i], float(toll[i])))
        return moves

    def _toll(self, full: np.ndarray) -> np.ndarray:
        """What one more MWh through each full line is worth."""
        lines, n = self.lines.iloc[full], self.units.n
        found = np.zeros(len(full))
        hours = n.snapshot_weightings.objective.iloc[self.t] or 1.0
        for type_, at in lines.groupby("type").indices.items():
            dynamic = components(n, str(type_)).dynamic
            for attr in ("mu_s_upper", "mu_s_lower"):
                if attr in dynamic and not dynamic[attr].empty:
                    now = dynamic[attr].iloc[self.t].reindex(lines["name"].iloc[at])
                    found[at] += np.abs(np.nan_to_num(now.to_numpy(float))) / hours
        return found

    def _moves(self, change: np.ndarray, cost: np.ndarray) -> list[Move]:
        table = self.units.table
        order = np.argsort(-np.abs(change))
        return [
            Move(
                table.type.iloc[i],
                table["name"].iloc[i],
                float(change[i]),
                float(cost[i]),
            )
            for i in order
            if abs(change[i]) > LEAST
        ]

    def without_limits(
        self, demand: np.ndarray, is_supply: bool = False
    ) -> Wish | None:
        """Serve one more MWh as if nothing on the way was full.

        With `is_supply`, there is one more MWh to use instead, and others give less.
        What is then used although it is full has kept that from happening.
        """
        table = self.units.table
        is_link = table.type.isin(CONVERTERS).to_numpy()
        runs = np.where(self.can_rise & self.can_fall, self.worth, self.cost)
        active = ~self.is_idle & ~(self.is_storage & ~(self.can_rise & self.can_fall))
        exists = table.capacity.to_numpy() > 0
        if is_supply:
            may_rise = is_link & exists
            may_fall = np.where(is_link, self.can_fall, self.can_fall & active)
        else:
            may_rise = np.where(is_link, exists, self.can_rise & active)
            may_fall = is_link & self.can_fall
        cost = np.where(is_link, self.cost, runs)
        scale = 1e-4 * (1 + np.nanmax(np.abs(self.price), initial=0.0))
        push, flows = self._angles
        count = len(self.units.buses)
        size = len(table)
        found = linprog(
            np.r_[cost + scale, -cost + scale, np.zeros(count)],
            A_eq=hstack([self.gives, -self.gives, push], format="csr"),
            b_eq=-demand if is_supply else demand,
            bounds=np.c_[
                np.r_[np.zeros(2 * size), np.full(count, -np.inf)],
                np.r_[
                    np.where(may_rise, 10.0, 0.0),
                    np.where(may_fall, 10.0, 0.0),
                    np.full(count, np.inf),
                ],
            ],
            method="highs",
        )
        if found.x is None:
            return None
        change = found.x[:size] - found.x[size : 2 * size]
        moves = self._moves(change, cost)
        lines = self.lines
        wanted = np.asarray(flows @ found.x[2 * size :]) * lines.full.to_numpy()
        full = [
            (float(wanted[i]), (lines.type.iloc[i], lines["name"].iloc[i]))
            for i in np.flatnonzero(wanted > 0.01)
        ]
        is_at_limit = is_link & ~self.can_rise & (change > 0.01)
        full += [
            (float(change[i]), (table.type.iloc[i], table["name"].iloc[i]))
            for i in np.flatnonzero(is_at_limit)
        ]
        full.sort(key=lambda pair: -pair[0])
        total = sum(move.amount for move in moves)
        return Wish(-total if is_supply else total, moves, [ref for _, ref in full])


_known: dict[int, Units] = {}


def units_of(n: pypsa.Network) -> Units:
    """Kept as long as the network itself."""
    key = id(n)
    if key not in _known:
        _known[key] = Units(n)
        weakref.finalize(n, _known.pop, key, None)
    return _known[key]
