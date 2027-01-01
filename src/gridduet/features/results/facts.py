"""Each statistic once per component, so that any grouping of it takes milliseconds.

PyPSA's `n.statistics` goes through all time series on every call, also if only the
grouping changes. Here it runs once per statistic, for each component and each of its
buses. What the user asks for is then a sum over a small table.
"""

import re
import weakref
from collections.abc import Sequence
from contextlib import suppress
from functools import cached_property
from typing import Any, Literal, Self, cast

import numpy as np
import pandas as pd
import pypsa
from pypsa.statistics.expressions import get_operation

from gridduet.core import groups
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.grid import components, is_bus
from gridduet.core.groups import COMPOSITE, KIND, TAGS
from gridduet.core.refs import Shown
from gridduet.features.results import limits, units
from gridduet.features.results.tables import hours_of, output, time_mean

GRID = ("Line", "Transformer")
"""They pass on the energy of others."""
KEY = ["type", "name", "port"]
KNOWN_ELSEWHERE = {"carrier", "type", "unit", "control", "generator", "sub_network"}
"""Texts of a bus that say nothing about where it is."""

ORIGIN = "new_or_existing"
"""The column that says what was there before the run, see `origins`."""
OWN = {*KEY, "bus", "bus_carrier", "carrier", "unit", "crosses", *TAGS}
"""Columns of the rows, which a column of the buses must not replace."""

GROWN = 1e-3
"""A smaller share of the capacity comes from the tolerance of the solver."""

Quantity = Literal[
    "power",
    "price",
    "stored",
    "curtailment",
    "demand",
    "available",
    "availability",
    "marginal_cost",
]
"""The last four are inputs, see `inputs.py`."""
MONEY = ("price", "marginal_cost")
"""They count with the hours of the objective, see `hours_of`."""
STORED = {"Store": "e", "StorageUnit": "state_of_charge"}
SERIES = {"price": {"Bus": "marginal_price"}, "stored": STORED}
OPERATING_COSTS = (
    "marginal_cost",
    "marginal_cost_dispatch",
    "marginal_cost_store",
    "marginal_cost_storage",
    "marginal_cost_quadratic",
    "spill_cost",
    "start_up_cost",
    "shut_down_cost",
    "stand_by_cost",
    "ramp_up_cost",
    "ramp_down_cost",
)
Direction = Literal["both", "supply", "withdrawal"]


def by_port(n: pypsa.Network, c: str, port: str = "", **_: Any) -> list[pd.Series]:
    """Group a statistic by component and port, which keeps every row apart."""
    names = n.c[c].static.index
    return [
        pd.Series(names, index=names, name="name"),
        pd.Series(port, index=names, name="port"),
    ]


def first_port(n: pypsa.Network, type_: str) -> str:
    """The port that carries what a component has only once, such as its cost."""
    return "0" if type_ in n.branch_components else ""


def by_end(whole: pd.Series, at_ports: pd.Series) -> pd.Series:
    """The size of a component as seen from each of its buses.

    That is its capacity at the first one, and elsewhere what it gives or takes there.
    """
    return whole.combine_first(at_ports.abs())


def component_of(rows: pd.DataFrame) -> pd.MultiIndex:
    return cast(pd.MultiIndex, cast(pd.MultiIndex, rows.index).droplevel(["_port"]))


def covered(
    rows: pd.DataFrame, chosen: Sequence[Shown], whole: bool = False
) -> pd.Series:
    """Which rows a selection stands for. A bus stands for everything at it.

    A carrier stands for all that has it, and for its buses. Of a link that is chosen
    with one of its buses, only that end counts. So the bus alone and the bus with all
    that is attached to it are the same.

    A composite is one element, so only what it exchanges with the rest of the network
    counts, and not what goes round inside. With `whole`, all of its parts count, for
    what each of them has only once, such as its cost.
    """
    names = component_of(rows)
    carriers = [ref.name for ref in chosen if ref.type == "Carrier"]
    at_bus = rows.bus.isin([ref.name for ref in chosen if ref.type == "Bus"])
    at_bus |= rows.bus_carrier.isin(carriers)
    is_chosen = names.isin([(ref.type, ref.name) for ref in chosen])
    is_chosen |= rows.carrier.isin(carriers).to_numpy()
    composites = [ref.name for ref in chosen if ref.type == "Composite"]
    of_composite = rows.composite.isin(composites) & (rows.type != "Bus")
    crossing = of_composite & rows.crosses
    # The price of a composite is that of the buses that it is connected to.
    crossing |= (rows.type == "Bus") & rows.bus.isin(rows.bus[crossing])
    if whole:
        crossing |= of_composite
    return at_bus | (is_chosen & ~names.isin(names[at_bus])) | crossing


def crosses(rows: pd.DataFrame) -> pd.Series:
    """Where parts of composites exchange something with the rest of the network.

    That is at each bus outside, and at one inside if something else is connected to it.
    """
    is_bus_row = rows.type == "Bus"
    owner = rows.composite[is_bus_row].set_axis(rows.bus[is_bus_row])
    own = rows.composite.to_numpy() == owner.reindex(rows.bus).to_numpy()
    foreign = rows.bus[~own & ~is_bus_row]
    return (rows.composite != "") & ~is_bus_row & (~own | rows.bus.isin(foreign))


def composites_of(c: Any) -> dict[str, np.ndarray]:
    """The composite that each component is part of and its type, or empty texts."""
    if COMPOSITE not in c.static or KIND not in c.static:
        nothing = np.full(len(c.static), "", dtype=object)
        return {COMPOSITE: nothing, KIND: nothing}
    is_part = c.static[KIND].fillna("") != ""
    return {
        column: c.static[column].where(is_part, "").to_numpy(object)
        for column in (COMPOSITE, KIND)
    }


def active(c: Any) -> pd.Index:
    return c.static.index[c.get_active_assets()]


def origins(n: pypsa.Network) -> pd.Series:
    """Whether the run has built a component, expanded it, or found it there.

    What has no capacity, such as a load, or what had none and cannot get any, is not
    listed.
    """
    found = []
    for type_, info in CATALOGUE.items():
        static = components(n, type_).static
        if info.capacity is None or static.empty:
            continue
        before = static[info.capacity]
        can_expand = static[f"{info.capacity}_extendable"].astype(bool)
        more = can_expand & (static[f"{info.capacity}_opt"] > before * (1 + GROWN))
        origin = pd.Series("existing", index=static.index, dtype=object)
        origin = origin.mask(more, "expanded")
        origin = origin.mask(before <= 0, "new")[(before > 0) | can_expand]
        keys = pd.MultiIndex.from_product([[type_], origin.index])
        found.append(origin.set_axis(keys))
    return pd.concat(found) if found else pd.Series(dtype=object)


def regions(n: pypsa.Network) -> dict[str, pd.Series]:
    """What groups the buses, such as `country`, with the label of each bus.

    That is each added group, and each other column that looks like one.
    """
    static = n.buses
    defaults = components(n, "Bus").defaults.index
    found: dict[str, pd.Series] = {}
    for group in groups.custom(n):
        # A group can be impossible to resolve, as in a cycle.
        with suppress(ValueError):
            if group not in OWN and not groups.keys(n, group):
                labels = groups.belongs(n, "Bus", group)
                if len(labels):
                    found[group] = labels.reindex(static.index).fillna("")
    for column in static.columns:
        if column in KNOWN_ELSEWHERE | OWN | set(groups.custom(n)) or (
            column in defaults and column != "location"
        ):
            continue
        values = static[column]
        is_text = pd.api.types.is_string_dtype(values)
        if is_text and 1 < values[values != ""].nunique() < len(values):
            found[str(column)] = values.fillna("")
    return found


def has_labels(n: pypsa.Network, group: str) -> bool:
    for type_ in CATALOGUE:
        with suppress(ValueError):
            if type_ not in groups.NO_MEMBERS and len(groups.belongs(n, type_, group)):
                return True
    return False


def label_rows(n: pypsa.Network, group: str, table: pd.DataFrame) -> pd.Series:
    """The label of each row: that of the component, or else that of the bus.

    What connects buses of several labels has none of its own, so each of its rows
    belongs to the label of its bus.
    """
    try:
        at_bus = groups.belongs(n, "Bus", group)
    except ValueError:  # Impossible to resolve, as in a cycle.
        at_bus = pd.Series(dtype=object)
    found = table.bus.map(at_bus).astype(object).fillna("")
    for type_ in table.type.unique():
        if type_ == "Bus":
            continue
        try:
            own = groups.belongs(n, type_, group)
        except ValueError:
            continue
        here = table.type == type_
        name, by_bus = table.name[here], found[here]
        # No label means none, also if the bus has one. Only between buses of several
        # labels does it say nothing.
        by_bus = by_bus.where(by_bus.groupby(name).transform("nunique") > 1, "")
        found[here] = name.map(own).fillna(by_bus)
    return found


class Rows:
    """What can be grouped: the components of a network and the buses they are at."""

    has_prices: bool

    def __init__(self, n: pypsa.Network) -> None:
        # Not the network itself, or neither of them could be forgotten.
        self._network = weakref.ref(n)
        self.regions = regions(n)
        """The groups of buses, which are places."""
        self.lent_members: dict[str, groups.Members] = {}
        """Of the groups of the shown network that this one lacks, see `lent.py`."""
        self.lent: tuple[weakref.ref[Rows], list[str], Self] | None = None

    @cached_property
    def labels(self) -> list[str]:
        """The groups that no bus is in, but other components are."""
        n = self.n
        known = [g for g in groups.custom(n) if g not in {*self.regions, *OWN}]
        return [g for g in known if not groups.keys(n, g) and has_labels(n, g)]

    @property
    def n(self) -> pypsa.Network:
        n = self._network()
        assert n is not None
        return n

    @cached_property
    def rows(self) -> pd.DataFrame:
        """One row for each component and each of its buses, with what groups them."""
        n = self.n
        parts = []
        for type_ in CATALOGUE:
            c = components(n, type_)
            if c.static.empty:
                continue
            names = c.static.index
            composites = composites_of(c)
            if type_ == "Bus":
                parts.append(
                    pd.DataFrame(
                        {
                            "type": type_,
                            "name": names,
                            "port": "",
                            "bus": names,
                            "carrier": c.static.carrier.to_numpy(),
                            **composites,
                        }
                    )
                )
            for attr in filter(is_bus, c.static.columns):
                carrier = c.static.carrier if "carrier" in c.static else ""
                part = pd.DataFrame(
                    {
                        "type": type_,
                        "name": names,
                        "port": attr[3:],
                        "bus": c.static[attr].to_numpy(),
                        **composites,
                    }
                )
                part["carrier"] = np.asarray(carrier) if len(names) else ""
                parts.append(part[part.bus.isin(n.buses.index)])
        columns = [*KEY, "bus", "carrier", COMPOSITE, KIND]
        table = (
            pd.concat(parts, ignore_index=True)
            if parts
            else pd.DataFrame(columns=columns)
        )
        table = table.astype({column: object for column in columns})
        buses = n.buses.reindex(table.bus)
        table["bus_carrier"] = buses.carrier.fillna("").to_numpy(object)
        table["unit"] = units.of_buses(n, table.bus)
        table["crosses"] = crosses(table)
        for region in self.regions:
            labels = self.regions[region].reindex(table.bus)
            table[region] = labels.fillna("").to_numpy(object)
        for group in (*self.regions, *self.labels):
            if group in groups.custom(n):
                table[group] = label_rows(n, group, table)
        return table.set_index(KEY, drop=False).rename_axis(["_type", "_name", "_port"])

    @cached_property
    def limits(self) -> pd.DataFrame:
        """Like `rows`, for the limits, which are at no bus. Only their price needs
        them."""
        # Without prices, as in a run with whole units, PyPSA leaves them at zero.
        found = limits.limits(self.n)
        found = found[found.mu.notna() & self.has_prices]
        rows = pd.DataFrame(
            {
                "type": "GlobalConstraint",
                "name": found.index,
                "port": "",
                "unit": [limits.unit_of(self.n, row) for _, row in found.iterrows()],
            },
            dtype=object,
        ).reindex(columns=self.rows.columns)
        rows = rows.astype(object).fillna("").assign(crosses=False)
        return rows.set_index(KEY, drop=False).rename_axis(["_type", "_name", "_port"])

    @cached_property
    def shown_carrier(self) -> pd.Series:
        """The carriers that the user sees.

        Loads and lines often have the carrier of their bus, or none. A chart that calls
        both of them "AC" would add them up.
        """
        rows = self.rows
        carrier = rows.carrier.fillna("").astype(object)
        plain = (carrier == "") | (
            rows.type.isin(("Load", *GRID)) & (carrier == rows.bus_carrier)
        )
        names = rows.type.where(rows.type != "Load", "Demand")
        return carrier.mask(plain & (rows.type != "Bus"), names)

    def _statistic(self, name: str, **options: Any) -> pd.Series:
        """One of PyPSA's statistics for each row, and NaN where it has none."""
        values = getattr(self.n.statistics, name)(
            groupby=by_port, nice_names=False, drop_zero=False, round=0, **options
        )
        if values.empty:
            return pd.Series(np.nan, index=self.rows.index)
        return values.reindex(self.rows.index)

    def _at_first_port(self, type_: str, names: pd.Index, values: Any) -> pd.Series:
        port = first_port(self.n, type_)
        index = pd.MultiIndex.from_product([[type_], names, [port]])
        return pd.Series(np.asarray(values, dtype=float), index=index)

    def _joined(self, parts: list[pd.Series]) -> pd.Series:
        """One value for each row, and NaN where no part has one."""
        parts = [part for part in parts if len(part)]
        if not parts:
            return pd.Series(np.nan, index=self.rows.index)
        return pd.concat(parts).reindex(self.rows.index)

    def over_time(
        self,
        quantity: Quantity,
        groups: pd.Series,
        direction: Direction = "both",
    ) -> pd.DataFrame:
        """Add up the time series of the rows in each group, one column per group."""
        raise NotImplementedError


class Facts(Rows):
    """The statistics of one solved network, each computed when it is first needed."""

    def __init__(self, n: pypsa.Network) -> None:
        add_zeros(n)
        super().__init__(n)

    @cached_property
    def rows(self) -> pd.DataFrame:
        rows = super().rows
        if ORIGIN in rows:
            # A group or a column of the user has this name.
            return rows
        found = origins(self.n)
        names = pd.MultiIndex.from_arrays([rows.type, rows["name"]])
        origin = found.reindex(names) if len(found) else pd.Series("", rows.index)
        return rows.assign(**{ORIGIN: origin.fillna("").to_numpy(object)})

    @cached_property
    def balance(self) -> pd.Series:
        return self._statistic("energy_balance", at_port="all")

    @cached_property
    def supply(self) -> pd.Series:
        return self._statistic("supply", at_port="all")

    @cached_property
    def withdrawal(self) -> pd.Series:
        # The same as the statistic, without another way through the time series.
        return (self.supply - self.balance).clip(lower=0)

    @cached_property
    def has_prices(self) -> bool:  # type: ignore[override]
        """A run with whole units has none."""
        return not self.price.dropna().empty

    @cached_property
    def revenue(self) -> pd.Series:
        if not self.has_prices:
            return pd.Series(np.nan, index=self.rows.index)
        return self._statistic("revenue", at_port="all")

    @cached_property
    def capacity(self) -> pd.Series:
        return self._statistic("optimal_capacity")

    @cached_property
    def capacity_at_ports(self) -> pd.Series:
        """What reaches each bus: negative where a component takes power."""
        return self._statistic("optimal_capacity", at_port="all")

    @cached_property
    def capacity_by_end(self) -> pd.Series:
        return by_end(self.capacity, self.capacity_at_ports)

    @cached_property
    def capacity_added(self) -> pd.Series:
        return self._statistic("expanded_capacity")

    @cached_property
    def is_reversed(self) -> pd.Series:
        """The second link of a pipeline that has one for each direction.

        PyPSA-Eur marks these. It is the same pipe, so its size counts once.
        """
        rows, links = self.rows, self.n.c.links.static
        if "reversed" not in links:
            return pd.Series(False, index=rows.index)
        marked = links.index[links.reversed.fillna(False).astype(bool)]
        return (rows.type == "Link") & rows["name"].isin(marked)

    def _times_length(self, capacity: pd.Series) -> pd.Series:
        parts = []
        for type_ in ("Line", "Link"):
            static = components(self.n, type_).static
            if "length" in static:
                known = static.length[static.length > 0]
                parts.append(self._at_first_port(type_, known.index, known))
        return self._joined(parts) * capacity.mask(self.is_reversed)

    @cached_property
    def grid_size(self) -> pd.Series:
        return self._times_length(self.capacity)

    @cached_property
    def grid_added(self) -> pd.Series:
        return self._times_length(self.capacity_added)

    @cached_property
    def storage_capacity(self) -> pd.Series:
        return self._statistic("optimal_capacity", storage=True)

    @cached_property
    def operation(self) -> pd.Series:
        """The mean over time of what a component does, regardless of its direction."""
        n, found = self.n, []
        hours = n.snapshot_weightings.generators.to_numpy()
        for type_, info in CATALOGUE.items():
            c = components(n, type_)
            if info.capacity is None or c.static.empty:
                continue
            series = get_operation(n, type_)
            names = series.columns.intersection(active(c))
            means = hours @ np.nan_to_num(np.abs(series[names].to_numpy()))
            found.append(self._at_first_port(type_, names, means / hours.sum()))
        return self._joined(found)

    @cached_property
    def operated_energy(self) -> pd.Series:
        """What the revenue is divided by for the market value.

        PyPSA divides the mean revenue by the mean power, so the hours are those of the
        revenue.
        """
        return self.operation * hours_of(self.n, is_price=True).sum()

    @cached_property
    def capital_cost(self) -> pd.Series:
        return self._statistic("capex")

    @cached_property
    def fixed_cost(self) -> pd.Series:
        """What it costs to keep a capacity ready, which `capex` leaves out."""
        return self._statistic("fom")

    @cached_property
    def operating_cost(self) -> pd.Series:
        # PyPSA multiplies a cost with all time series also if it is zero everywhere.
        used = [name for name in OPERATING_COSTS if self._is_used(name)]
        if not used:
            return self.capital_cost * 0.0
        return self._statistic("opex", cost_types=used)

    def _is_used(self, attr: str) -> bool:
        for type_ in CATALOGUE:
            c = components(self.n, type_)
            if attr in c.static and (c.static[attr].fillna(0) != 0).any():
                return True
            if attr in c.dynamic and not c.dynamic[attr].empty:
                return True
            extra = c.dynamic.get(f"{attr}_piecewise_opt")
            if extra is not None and not extra.empty:
                return True
        return False

    @cached_property
    def total_cost(self) -> pd.Series:
        costs = [self.capital_cost, self.fixed_cost, self.operating_cost]
        parts = pd.concat(costs, axis=1)
        return parts.sum(axis=1, min_count=1)

    @cached_property
    def curtailment(self) -> pd.Series:
        """Only for components whose availability changes over time, like wind.

        The formula of PyPSA, which also goes through all others.
        """
        n, found = self.n, []
        for type_ in CATALOGUE:
            unused = self._unused(type_)
            if unused.empty:
                continue
            hours = n.snapshot_weightings.generators.to_numpy()
            energy = hours @ unused.to_numpy()
            found.append(self._at_first_port(type_, unused.columns, energy))
        return self._joined(found)

    def _unused(self, type_: str, among: pd.Index | None = None) -> pd.DataFrame:
        """The curtailed power over time, of those that can have any."""
        c = components(self.n, type_)
        if "p_max_pu" not in c.dynamic or "p" not in c.dynamic:
            return pd.DataFrame(index=self.n.snapshots)
        names = c.dynamic["p_max_pu"].columns.intersection(active(c))
        if among is not None:
            names = names.intersection(among)
        if names.empty:
            return pd.DataFrame(index=self.n.snapshots)
        available = c.dynamic["p_max_pu"][names].to_numpy()
        available = available * c.static.p_nom_opt[names].to_numpy()
        unused = np.clip(available - c.dynamic["p"][names].to_numpy(), 0, None)
        return pd.DataFrame(unused, index=self.n.snapshots, columns=names)

    @cached_property
    def price(self) -> pd.Series:
        means = time_mean(self.n, output(self.n, "Bus", "marginal_price"), True)
        return self._joined([self._at_first_port("Bus", means.index, means)])

    @cached_property
    def limit_price(self) -> pd.Series:
        found = limits.prices(self.n).reindex(self.limits["name"])
        return pd.Series(found.to_numpy(), index=self.limits.index)

    @cached_property
    def stored(self) -> pd.Series:
        """The mean energy in stores."""
        found = []
        for type_, attr in STORED.items():
            level = components(self.n, type_).dynamic[attr]
            if not level.empty:
                means = time_mean(self.n, level)
                found.append(self._at_first_port(type_, level.columns, means))
        return self._joined(found)

    def over_time(
        self,
        quantity: Quantity,
        groups: pd.Series,
        direction: Direction = "both",
    ) -> pd.DataFrame:
        """Add up the time series of the rows in each group, one column per group.

        `groups` has the index of some rows. As a product of two matrices, this takes
        a fraction of the time that pandas needs.
        """
        names, codes = np.unique(groups.to_numpy(str), return_inverse=True)
        n = self.n
        total = np.zeros((len(n.snapshots), len(names)))
        index = groups.index
        types = index.get_level_values(0).to_numpy()
        ports = index.get_level_values(2).to_numpy()
        for type_, port in dict.fromkeys(zip(types, ports, strict=True)):
            chosen = np.flatnonzero((types == type_) & (ports == port))
            if quantity == "curtailment":
                if port != first_port(n, type_):
                    continue
                members = index.get_level_values(1)[chosen]
                unused = self._unused(type_, members)
                at = members.get_indexer(unused.columns)
                values = np.nan_to_num(unused.to_numpy())
                total += series_product(values, codes[chosen][at], len(names))
                continue
            attr = f"p{port}" if quantity == "power" else SERIES[quantity].get(type_)
            c = components(n, type_)
            if attr is None or attr not in c.dynamic:
                continue
            members = index.get_level_values(1)[chosen]
            series = c.dynamic[attr]
            at = series.columns.get_indexer(members)
            values = series.to_numpy()
            if len(at) < len(series.columns) or (at != np.arange(len(at))).any():
                values = values[:, at]
            sign: Any = 1.0
            if quantity == "power" and type_ in n.branch_components:
                sign = -1.0
            elif quantity == "power" and "sign" in c.static:
                sign = c.static.sign[members].to_numpy(float)
            if direction != "both":
                values = np.clip(values * sign, 0, None)
                if direction == "withdrawal":
                    values = values - series.to_numpy()[:, at] * sign
                sign = 1.0
            # PyPSA leaves out what it does not know.
            if quantity != "price" and np.isnan(values).any():
                values = np.nan_to_num(values)
            total += series_product(values, codes[chosen], len(names), sign)
        return pd.DataFrame(total, index=n.snapshots, columns=names)


def series_product(
    values: np.ndarray, codes: np.ndarray, count: int, sign: Any = 1.0
) -> np.ndarray:
    """Add up the columns with the same code, as a product of two matrices."""
    weights = np.zeros((len(codes), count))
    weights[np.arange(len(codes)), codes] = sign
    return cast(np.ndarray, values @ weights)


def add_zeros(n: pypsa.Network) -> None:
    """Give PyPSA the series back that are zero throughout, see `output`."""
    for type_, info in CATALOGUE.items():
        c = components(n, type_)
        if type_ == "Link" and c.dynamic["p"].empty:
            # Older files have only `p0`. PyPSA reads it if `p` is empty, but not if it
            # is full of zeros.
            c.dynamic["p"] = c.dynamic["p0"]
        ports = [attr for attr in c.dynamic if re.fullmatch(r"p\d*", attr)]
        for attr in {*info.result_series, *ports}:
            c.dynamic[attr] = output(n, type_, attr)


_known: dict[int, Facts] = {}


def facts(n: pypsa.Network) -> Facts:
    """The statistics of a network, kept as long as the network itself.

    Results do not change once they are there, so nothing has to be computed again.
    """
    key = id(n)
    if key not in _known:
        _known[key] = Facts(n)
        weakref.finalize(n, _known.pop, key, None)
    return _known[key]
