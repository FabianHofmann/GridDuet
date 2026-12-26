"""What the inputs say before any run: the part of the statistics that needs no solver.

The charts group and filter these numbers in the same way as those of the results.
"""

import weakref
from functools import cached_property
from typing import Any

import numpy as np
import pandas as pd
import pypsa
from pypsa.statistics.expressions import port_efficiency

from pypsa_gui.core.catalogue import CATALOGUE
from pypsa_gui.core.grid import components
from pypsa_gui.features.results.facts import (
    GRID,
    MONEY,
    Direction,
    Quantity,
    Rows,
    active,
    by_end,
    series_product,
)
from pypsa_gui.features.results.tables import hours_of


def finite(values: pd.Series) -> pd.Series:
    """Without unlimited capacities, such as load shedding, which hide all others."""
    return values.where(np.isfinite(values))


class InputFacts(Rows):
    """The numbers of a network as it is now, each computed when it is first needed."""

    has_prices = False

    def dense(self, type_: str, attr: str) -> pd.DataFrame:
        """An input of all active components over time, also where it is constant."""
        c = components(self.n, type_)
        names = active(c)
        varying = c.dynamic[attr].columns.intersection(names)
        constant = c.static.loc[names, attr].to_numpy(float)
        table = np.array([constant] * len(self.n.snapshots))
        table[:, names.get_indexer(varying)] = c.dynamic[attr][varying].to_numpy(float)
        return pd.DataFrame(table, index=self.n.snapshots, columns=names)

    def series(self, quantity: Quantity) -> dict[str, pd.DataFrame]:
        """The time series behind a statistic, for each type that has it."""
        if quantity not in self._series:
            self._series[quantity] = self._read(quantity)
        return self._series[quantity]

    @cached_property
    def _series(self) -> dict[Quantity, dict[str, pd.DataFrame]]:
        return {}

    def _read(self, quantity: Quantity) -> dict[str, pd.DataFrame]:
        if quantity == "demand":
            sign = components(self.n, "Load").static.sign
            demand = self.dense("Load", "p_set").fillna(0.0)
            return {"Load": demand * -sign[demand.columns].astype(float)}
        if quantity == "availability":
            share = self.dense("Generator", "p_max_pu")
            # Those that are always available would hide the wind and the sun.
            return {"Generator": share.loc[:, (share != 1).any()]}
        if quantity == "available":
            share = self.dense("Generator", "p_max_pu")
            capacity = components(self.n, "Generator").static.p_nom[share.columns]
            return {"Generator": (share * capacity).loc[:, np.isfinite(capacity)]}
        found = {}
        for type_ in CATALOGUE:
            c = components(self.n, type_)
            if type_ in GRID or "marginal_cost" not in c.static or c.static.empty:
                continue
            costs = self.dense(type_, "marginal_cost")
            if type_ != "Generator":
                # Most links and stores have none, which says nothing about others.
                costs = costs.loc[:, (costs != 0).any()]
            found[type_] = costs
        return found

    def _over_hours(self, quantity: Quantity, is_mean: bool) -> pd.Series:
        """The sum or the mean over time. Some snapshots stand for more hours."""
        hours = hours_of(self.n, is_price=quantity in MONEY).to_numpy(float)
        found = []
        for type_, series in self.series(quantity).items():
            values = hours @ series.to_numpy()
            if is_mean:
                values = values / hours.sum()
            found.append(self._at_first_port(type_, series.columns, values))
        return self._joined(found)

    @cached_property
    def demand(self) -> pd.Series:
        return self._over_hours("demand", is_mean=False)

    @cached_property
    def available(self) -> pd.Series:
        """What the generators could give at most, without any limit of the grid."""
        return self._over_hours("available", is_mean=False)

    @cached_property
    def availability(self) -> pd.Series:
        return self._over_hours("availability", is_mean=True)

    @cached_property
    def marginal_cost(self) -> pd.Series:
        return self._over_hours("marginal_cost", is_mean=True)

    @cached_property
    def installed(self) -> pd.Series:
        return finite(self._statistic("installed_capacity"))

    @cached_property
    def installed_at_ports(self) -> pd.Series:
        """What reaches each bus: negative where a component takes power."""
        return finite(self._statistic("installed_capacity", at_port="all"))

    @cached_property
    def installed_by_end(self) -> pd.Series:
        return by_end(self.installed, self.installed_at_ports)

    @cached_property
    def installed_storage(self) -> pd.Series:
        return finite(self._statistic("installed_capacity", storage=True))

    @cached_property
    def installed_cost(self) -> pd.Series:
        return finite(self._statistic("installed_capex"))

    @cached_property
    def expansion_limit(self) -> pd.Series:
        """The largest capacity that a run may choose. Infinite without a limit."""
        return self._of_expandable(lambda c, attr: c.static[f"{attr}_max"])

    @cached_property
    def limit_at_ports(self) -> pd.Series:
        """What reaches each bus: negative where a component takes power."""
        rows = self.rows
        limit = self.expansion_limit.dropna().groupby(level=[0, 1]).first()
        found = []
        for type_, port in dict.fromkeys(zip(rows.type, rows.port, strict=True)):
            if type_ not in limit.index.unique(0):
                continue
            of_type = limit[type_]
            share = port_efficiency(self.n, type_, port)[of_type.index]
            index = pd.MultiIndex.from_product([[type_], of_type.index, [port]])
            found.append(pd.Series((of_type * share).to_numpy(float), index=index))
        return self._joined(found)

    @cached_property
    def limit_by_end(self) -> pd.Series:
        return by_end(self.expansion_limit, self.limit_at_ports)

    @cached_property
    def investment_cost(self) -> pd.Series:
        """For one MW, as PyPSA counts it: with an annuity if there is a lifetime."""
        return self._of_expandable(lambda c, attr: c.capital_cost)

    def _of_expandable(self, read: Any) -> pd.Series:
        found = []
        for type_, info in CATALOGUE.items():
            c = components(self.n, type_)
            if info.capacity is None or c.static.empty:
                continue
            names = active(c)
            names = names[c.static[f"{info.capacity}_extendable"][names].astype(bool)]
            values = read(c, info.capacity)[names]
            found.append(self._at_first_port(type_, names, values))
        return self._joined(found)

    def over_time(
        self, quantity: Quantity, groups: pd.Series, direction: Direction = "both"
    ) -> pd.DataFrame:
        """Add up the time series of the rows in each group, one column per group."""
        names, codes = np.unique(groups.to_numpy(str), return_inverse=True)
        total = np.zeros((len(self.n.snapshots), len(names)))
        types = groups.index.get_level_values(0).to_numpy()
        for type_, series in self.series(quantity).items():
            chosen = np.flatnonzero(types == type_)
            members = groups.index.get_level_values(1)[chosen]
            values = series[members].to_numpy()
            total += series_product(values, codes[chosen], len(names))
        return pd.DataFrame(total, index=self.n.snapshots, columns=names)


_known: dict[int, tuple[int, InputFacts]] = {}


def input_facts(n: pypsa.Network, state_id: int) -> InputFacts:
    """The numbers of a network, kept until it is edited."""
    key = id(n)
    if key not in _known:
        weakref.finalize(n, _known.pop, key, None)
    if key not in _known or _known[key][0] != state_id:
        _known[key] = (state_id, InputFacts(n))
    return _known[key][1]
