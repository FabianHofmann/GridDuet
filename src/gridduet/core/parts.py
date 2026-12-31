"""One scenario and one investment period of a network, as a network of its own.

PyPSA stores scenarios and periods as further levels of its tables. The rest of the
application does not know them: it reads and changes simple networks.
"""

import gc
import math
import threading
from collections.abc import Callable, Sequence
from copy import deepcopy
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict, cast

import numpy as np
import pandas as pd
import pypsa
import xarray as xr
from pydantic import BaseModel, ConfigDict, Field

from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.limits import counts_energy


class Scenario(TypedDict):
    name: str
    weight: float


class Period(TypedDict):
    year: int
    years: float
    """How many years it stands for."""
    weight: float
    """How much its costs count in the objective."""


Dimension = Literal["network", "run", "scenario", "period"]


class Cases(BaseModel):
    """What to compare. Each combination is one case. By default those that the views
    show."""

    model_config = ConfigDict(extra="forbid")
    networks: Annotated[
        list[int],
        Field(description="Ids of `networks` in get_state"),
    ] = []
    runs: Annotated[
        list[str],
        Field(description="Names of solved `runs` of the sensitivity or workflow"),
    ] = []
    scenarios: list[str] = []
    expected: Annotated[
        bool,
        Field(
            description="Also the mean of all scenarios, weighted by their "
            "probability. Without `scenarios`, only this"
        ),
    ] = False
    periods: list[int] = []
    total: Annotated[
        bool,
        Field(
            description="Also the sum over all periods: energy times their years, "
            "money with their weights in the objective. Without `periods`, only this"
        ),
    ] = False
    difference: Annotated[
        Dimension | None,
        Field(description="Subtract the first run, scenario or period, or `reference`"),
    ] = None
    reference: Annotated[
        int | None,
        Field(
            description="Id of the network to subtract. By default the one that the "
            "first is a copy of, if that is among them, and else the first"
        ),
    ] = None


class ShownCases(TypedDict):
    """The same as `Cases`, with what the views show if nothing else is chosen."""

    networks: list[int]
    runs: list[str]
    scenarios: list[str]
    expected: bool
    periods: list[int]
    total: bool
    difference: Dimension | None
    reference: int | None
    """Which of several networks the others are compared with."""


class Parts(TypedDict):
    scenarios: list[Scenario]
    periods: list[Period]
    scenario: str | None
    """The one that all views show."""
    period: int | None
    """The one that the results show."""
    cases: ShownCases
    """What the statistics compare. The first scenario and period are the reference."""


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
    chosen = n.snapshots.get_level_values("period") == period
    snapshots = pd.Index(n.snapshots[chosen].get_level_values(1), name="snapshot")
    part = with_snapshots(n, chosen, snapshots)
    for c in n.components:
        if "active" in c.static and not c.static.empty:
            part.c[c.name].static["active"] = c.get_active_assets(period)
    return part


def with_snapshots(
    n: pypsa.Network, chosen: np.ndarray, snapshots: pd.Index
) -> pypsa.Network:
    """A copy with some of the snapshots, which can get other names."""
    part = copy_network(n)
    part.set_snapshots(cast(Any, snapshots))
    part.snapshot_weightings = n.snapshot_weightings[chosen].set_axis(snapshots)
    for c in n.components:
        if c.static.empty:
            continue
        for attr, series in c.dynamic.items():
            part.c[c.name].dynamic[attr] = series[chosen].set_axis(snapshots, axis=0)
    return part


def scenario_results(n: pypsa.Network, scenario: str | None) -> pypsa.Network:
    """One scenario of a solved network."""
    part = one_scenario(n, scenario)
    if part is not n:
        # The solver sees the cost of a scenario times its probability.
        weight = next(s["weight"] for s in scenarios(n) if s["name"] == scenario)
        prices = part.c.buses.dynamic["marginal_price"]
        part.c.buses.dynamic["marginal_price"] = prices / (weight or math.nan)
        divide_duals(part, weight)
    return part


def period_results(n: pypsa.Network, period: int) -> pypsa.Network:
    """One investment period of a solved network, or of one scenario of it."""
    part = one_period(n, period)
    if part is not n:
        # The solver sees its cost times its weight. Prices are free of it already.
        divide_duals(part, float(n.investment_period_weightings.objective[period]))
        c = part.c["GlobalConstraint"]
        if not c.static.empty and "mu" in c.static:
            of_period = c.static.investment_period
            is_other = of_period.notna() & (of_period != period)
            # Such a limit counts the energy of all years, but the costs are of one.
            years = float(n.investment_period_weightings.years[period])
            rows = [row for _, row in c.static.iterrows()]
            factors = [years if counts_energy(row) else 1.0 for row in rows]
            c.static = c.static.assign(mu=c.static.mu.mask(is_other) * factors)
    return part


def divide_duals(n: pypsa.Network, weight: float) -> None:
    """The value of each limit over time, without a weight that the solver sees."""
    for c in n.components:
        for attr in [attr for attr in c.dynamic if attr.startswith("mu_")]:
            c.dynamic[attr] = c.dynamic[attr] / (weight or math.nan)
    c = n.c["GlobalConstraint"]
    if not c.static.empty and "mu" in c.static:
        c.static = c.static.assign(mu=c.static.mu / (weight or math.nan))


def fit(
    networks: Sequence[pypsa.Network],
    cases: Cases,
    shown: Sequence[tuple[str | None, int | None]],
) -> Cases:
    """Leave out what no network has. What is missing is what each of them shows."""
    known = {name for n in networks if n.has_scenarios for name in n.scenarios}
    names = [name for name in dict.fromkeys(cases.scenarios) if name in known]
    expected = cases.expected and bool(known)
    if not names and not expected:
        names = list(dict.fromkeys(name for name, _ in shown if name is not None))
    known_years = {year for n in networks if n.has_periods for year in n.periods}
    years = [year for year in dict.fromkeys(cases.periods) if year in known_years]
    total = cases.total and bool(known_years)
    if not years and not total:
        years = list(dict.fromkeys(year for _, year in shown if year is not None))
    found = Cases(scenarios=names, expected=expected, periods=years, total=total)
    if cases.difference is not None and count(found)[cases.difference] > 1:
        found.difference = cases.difference
    return found


def first(cases: Cases) -> Cases:
    """What a view with room for one case shows."""
    return Cases(
        networks=cases.networks[:1],
        runs=cases.runs[:1],
        scenarios=cases.scenarios[:1],
        expected=cases.expected and not cases.scenarios,
        periods=cases.periods[:1],
        total=cases.total and not cases.periods,
    )


def count(cases: Cases) -> dict[Dimension, int]:
    """How many there are of each, also counting what adds up others."""
    return {
        "network": len(cases.networks),
        "run": len(cases.runs),
        "scenario": len(cases.scenarios) + cases.expected,
        "period": len(cases.periods) + cases.total,
    }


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


FILES = threading.RLock()
"""NetCDF crashes if two threads use it at once. Who holds this must not wait for the
lock of the session, because others wait for this one while they hold that."""


def save(n: pypsa.Network, file: Path, compress: bool = True) -> xr.Dataset:
    """Without compression, a file is larger, but written about ten times faster."""
    with FILES:
        return n.export_to_netcdf(
            file, compression=None if compress else {"zlib": False}
        )


def load(file: Path) -> pypsa.Network:
    with FILES:
        try:
            n = pypsa.Network(file)
        except Exception as error:
            problem = str(error) or type(error).__name__
        else:
            return complete_all(n)
        # The first error is gone here, and would keep the file open. A damaged file can
        # also stay open in a cycle of objects.
        gc.collect()
    raise OSError(problem)


def complete_all(n: pypsa.Network) -> pypsa.Network:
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
        # Some results, such as losses and most shadow prices, have no default.
        is_input = str(c.defaults.status.get(attr, "")).startswith("Input")
        if is_input and len(known.columns):
            steady = known.columns[(known == known.iloc[0]).all()]
            c.static.loc[steady, attr] = known.iloc[0][steady]
        if missing.empty or known.columns.empty:
            continue
        if is_input:
            values = c.static.loc[missing, attr].to_numpy()
        else:
            default = math.nan if attr.startswith("mu_") else 0.0
            values = [c.defaults.default.get(attr, default)] * len(missing)
        constant = pd.DataFrame(
            [values] * len(series), index=series.index, columns=missing
        )
        c.dynamic[attr] = pd.concat([known, constant], axis=1)[every]
