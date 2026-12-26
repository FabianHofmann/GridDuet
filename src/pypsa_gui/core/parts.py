"""One scenario and one investment period of a network, as a network of its own.

PyPSA stores scenarios and periods as further levels of its tables. The rest of the
application does not know them: it reads and changes simple networks.
"""

import math
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any, TypedDict, cast

import pandas as pd
import pypsa

from pypsa_gui.core.catalogue import CATALOGUE, ComponentType


class Scenario(TypedDict):
    name: str
    weight: float


class Period(TypedDict):
    year: int
    years: float
    """How many years it stands for."""
    weight: float
    """How much its costs count in the objective."""


class Parts(TypedDict):
    scenarios: list[Scenario]
    periods: list[Period]
    scenario: str | None
    """The one that all views show."""
    period: int | None
    """The one that the results show."""


def copy_network(n: pypsa.Network) -> pypsa.Network:
    """Copy a network without another copy of its time series in memory.

    Both networks use the same values until one of them changes some. Then pandas
    copies that table first, so a change never shows in the other network.
    """
    shared: dict[int, Any] = {
        id(series): series.copy(deep=False)
        for c in n.components
        for series in c.dynamic.values()
    }
    return deepcopy(n, shared)


def scenarios(n: pypsa.Network) -> list[Scenario]:
    if not n.has_scenarios:
        return []
    weights = n.scenario_weightings["weight"]
    return [{"name": str(k), "weight": float(v)} for k, v in weights.items()]


def periods(n: pypsa.Network) -> list[Period]:
    if not n.has_periods:
        return []
    table = n.investment_period_weightings
    return [
        {"year": int(year), "years": float(years), "weight": float(weight)}
        for year, years, weight in zip(
            table.index.tolist(), table.years, table.objective, strict=True
        )
    ]


def one_scenario(n: pypsa.Network, scenario: str | None) -> pypsa.Network:
    if scenario is None or not n.has_scenarios:
        return n
    part = n.get_scenario(scenario)
    part.name = n.name
    for c in part.components:
        inputs = c.defaults.index[c.defaults.status.str.startswith("Input")]
        for attr in inputs.intersection(list(c.dynamic)):
            # See `complete`: these are no time series in this scenario.
            series = c.dynamic[attr]
            value = c.static[attr].reindex(series.columns)
            constant = (series == value) | (series.isna() & value.isna())
            c.dynamic[attr] = series.loc[:, ~constant.all()]
    return part


def one_period(n: pypsa.Network, period: int | None) -> pypsa.Network:
    """Only the snapshots of a period, and what exists then as active."""
    if period is None or not n.has_periods:
        return n
    part = copy_network(n)
    chosen = n.snapshots.get_level_values("period") == period
    snapshots = pd.Index(n.snapshots[chosen].get_level_values(1), name="snapshot")
    part.set_snapshots(list(snapshots))
    part.snapshot_weightings = n.snapshot_weightings[chosen].set_axis(snapshots)
    for c in n.components:
        if c.static.empty:
            continue
        for attr, series in c.dynamic.items():
            part.c[c.name].dynamic[attr] = series[chosen].set_axis(snapshots, axis=0)
        if "active" in c.static:
            part.c[c.name].static["active"] = c.get_active_assets(period)
    return part


def results(
    n: pypsa.Network, scenario: str | None, period: int | None
) -> pypsa.Network:
    """One part of a solved network."""
    part = one_period(one_scenario(n, scenario), period)
    if n.has_scenarios and scenario is not None:
        # The solver sees the cost of a scenario times its probability.
        weight = next(s["weight"] for s in scenarios(n) if s["name"] == scenario)
        prices = part.c.buses.dynamic["marginal_price"]
        part.c.buses.dynamic["marginal_price"] = prices / (weight or math.nan)
        divide_duals(part, weight)
    if n.has_periods and period is not None:
        # And that of a period times its weight. Prices are free of it already.
        divide_duals(part, float(n.investment_period_weightings.objective[period]))
    return part


def divide_duals(n: pypsa.Network, weight: float) -> None:
    """The value of each limit over time, without a weight that the solver sees."""
    for c in n.components:
        for attr in [attr for attr in c.dynamic if attr.startswith("mu_")]:
            c.dynamic[attr] = c.dynamic[attr] / (weight or math.nan)


def change(
    n: pypsa.Network,
    type_: ComponentType,
    scenario: str | None,
    edit: Callable[[pypsa.Network], None],
) -> None:
    """Change components of one type in one scenario, or in all of them with None.

    `edit` gets a network with this type and the buses only, because a copy of all
    would take long.
    """
    if not n.has_scenarios:
        return edit(n)
    plural = CATALOGUE[type_].plural
    found = {name: extract(n, name, {plural, "buses"}) for name in n.scenarios}
    for name in found if scenario is None else [scenario]:
        edit(found[name])
    c = n.c[plural]
    c.static = pd.concat(
        {k: part.c[plural].static for k, part in found.items()}, names=["scenario"]
    )
    for attr in list(c.dynamic):
        series = {k: part.c[plural].dynamic[attr] for k, part in found.items()}
        c.dynamic[attr] = pd.concat(series, axis=1, names=["scenario"])
    complete(n, c)


def extract(n: pypsa.Network, scenario: str, plurals: set[str]) -> pypsa.Network:
    part = pypsa.Network()
    part.set_snapshots(cast(Any, n.snapshots))
    for plural in plurals:
        old, new = n.c[plural], part.c[plural]
        new.ctype = old.ctype
        new.static = old.static.xs(scenario, level="scenario")
        for attr, series in old.dynamic.items():
            own = series.columns.get_level_values("scenario") == scenario
            new.dynamic[attr] = series.loc[:, own].droplevel("scenario", axis=1)
    return part


def load(file: Path) -> pypsa.Network:
    n = pypsa.Network(file)
    if n.has_scenarios:
        for c in n.components:
            complete(n, c)
    return n


def complete(n: pypsa.Network, c: Any) -> None:
    """Give each component a time series in all scenarios or in none.

    PyPSA cannot take one scenario out of a network otherwise, and writes files in
    which the constant values of the other scenarios are missing. It also leaves out
    a series that is always at the default, so a value that never changes counts as
    the constant one too.
    """
    for attr, series in c.dynamic.items():
        every = pd.MultiIndex.from_product(
            [n.scenarios, series.columns.unique("name")], names=series.columns.names
        )
        known = series.loc[:, series.notna().any()]
        missing = every.difference(known.columns)
        is_input = c.defaults.status[attr].startswith("Input")
        if is_input and len(known.columns):
            steady = known.columns[(known == known.iloc[0]).all()]
            c.static.loc[steady, attr] = known.iloc[0][steady]
        if missing.empty or known.columns.empty:
            continue
        if is_input:
            values = c.static.loc[missing, attr].to_numpy()
        else:
            values = [c.defaults.default[attr]] * len(missing)
        constant = pd.DataFrame(
            [values] * len(series), index=series.index, columns=missing
        )
        c.dynamic[attr] = pd.concat([known, constant], axis=1)[every]
