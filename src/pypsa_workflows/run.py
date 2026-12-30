"""What a stage can run."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
import pandas as pd
import pypsa

from pypsa_workflows.handover import KINDS

if TYPE_CHECKING:
    from pypsa_workflows.workflow import Stage

Runner = Callable[[pypsa.Network, "Stage", pd.Index], tuple[str, pd.Index]]
"""Changes the given network, or raises `StageFailed`.

It returns a message, and the snapshots that have results now.

It gets the network with all changes of the stage, the stage, and the snapshots that the
stage before has solved. An external tool can be one, too.
"""


class StageFailed(Exception):
    """A stage without a solution, with a message for the user."""


@dataclass(frozen=True)
class StageResult:
    """What came of a stage. Only a solved one has a network."""

    stage: Stage
    status: Literal["ok", "failed", "skipped"]
    message: str = ""
    network: pypsa.Network | None = None


def optimize(
    n: pypsa.Network, stage: Stage, snapshots: pd.Index
) -> tuple[str, pd.Index]:
    """Minimise the total cost. `options` are arguments of ``n.optimize``."""
    options = dict(stage.options)
    options["snapshots"] = _between(n, options.get("snapshots"))
    options.setdefault("multi_investment_periods", n.has_periods)
    if stage.overrides:
        options["overrides"] = list(stage.overrides)
    status, condition = n.optimize(**options)
    if status != "ok":
        msg = f"No solution: {condition}."
        raise StageFailed(msg)
    return f"Objective: {n.objective:,.2f}", options["snapshots"]


def power_flow(
    n: pypsa.Network, stage: Stage, snapshots: pd.Index
) -> tuple[str, pd.Index]:
    """Solve the non-linear power flow for the solved snapshots of the stage before.

    `options` are arguments of ``n.pf``. By default, all generators of a grid share its
    losses, in proportion to their dispatch. It fails if a snapshot does not converge,
    because its numbers would mean nothing. Prices of the stage before are dropped.
    """
    if n.has_scenarios or n.has_periods:
        # `n.pf` would use what is only built later.
        what = "scenarios" if n.has_scenarios else "investment periods"
        msg = f"PyPSA has no power flow with {what}."
        raise StageFailed(msg)
    options: dict[str, Any] = {"distribute_slack": True, **stage.options}
    chosen = options.pop("snapshots", None)
    wanted = snapshots if chosen is None else _between(n, chosen)
    given = {
        name: n.components[name].dynamic["p_set"]
        for name in ("Generator", "StorageUnit", "Store", "Link", "Process")
    }
    if "p" in stage.handover.rules and not wanted.isin(snapshots).all():
        first = wanted[~wanted.isin(snapshots)][0]
        msg = f"The stage before has no dispatch at {first} to hand over."
        raise StageFailed(msg)
    _fill_set_points(n, given, wanted)
    helpers, weights = _slack(n, wanted)
    if options["distribute_slack"]:
        options.setdefault("slack_weights", weights)
    found = n.pf(wanted, **options)
    missing = n.c.generators.dynamic.p[list(helpers)].abs().max()
    n.remove("Generator", list(helpers))
    for name, series in given.items():
        n.components[name].dynamic["p_set"] = series
    converged = pd.DataFrame(found["converged"]).all(axis=1)
    if not converged.all():
        first = converged.index[~converged][0]
        msg = (
            f"The power flow converged in {int(converged.sum())} of {len(converged)} "
            f"snapshots only. The first without a solution is {first}."
        )
        raise StageFailed(msg)
    _drop_prices(n)
    message = f"Converged in all {len(converged)} snapshots"
    for helper, power in missing.items():
        if power > NO_BALANCE:
            message += (
                f". '{helpers[helper]}' is out of balance by up to {power:,.1f} MW"
            )
    return message, wanted


RUNNERS: Mapping[str, Runner] = {"optimize": optimize, "power_flow": power_flow}


NO_BALANCE = 0.1
"""In MW. Less comes from the tolerance of the solver."""


def _fill_set_points(
    n: pypsa.Network, given: Mapping[str, pd.DataFrame], snapshots: pd.Index
) -> None:
    """Let what has no set point stand still.

    PyPSA says so with NaN, which would spread to the results.
    """
    idle = pd.Series(True, snapshots)
    for component in given:
        dispatch = n.get_switchable_as_dense(component, "p_set").loc[snapshots]
        idle &= dispatch.isna().all(axis=1)
    if idle.any():
        msg = (
            f"Nothing has a dispatch at {idle.index[idle][0]}. Hand over `p` from "
            "an optimization of all these snapshots."
        )
        raise StageFailed(msg)
    for component, series in given.items():
        if n.components[component].static.empty:
            continue
        dense = n.get_switchable_as_dense(component, "p_set")
        if (gaps := dense.columns[dense.isna().any()]).size:
            others = series.drop(columns=gaps, errors="ignore")
            filled = others.join(dense[gaps].fillna(0.0))
            n.components[component].dynamic["p_set"] = filled


def _drop_prices(n: pypsa.Network) -> None:
    """Forget the prices of an optimisation, which are not those of a power flow."""
    for component in KINDS:
        c = n.components[component]
        if c.static.empty:
            continue
        for name in ("marginal_price", "mu"):
            if name in c.static:
                c.static[name] = np.nan
        for name in list(c.dynamic):
            if name == "marginal_price" or name.startswith("mu_"):
                c.dynamic[name] = c.dynamic[name] * np.nan


def _slack(
    n: pypsa.Network, snapshots: pd.Index
) -> tuple[dict[str, str], dict[str, Any]]:
    """Return the added generators with their bus, and who takes the slack in each grid.

    ``n.pf`` needs a generator in each sub-network, but a bus with only links and stores
    has none, such as one of hydrogen.
    """
    n.determine_network_topology()
    dispatch = n.get_switchable_as_dense("Generator", "p_set").loc[snapshots]
    helpers: dict[str, str] = {}
    weights: dict[str, Any] = {}
    for grid in n.c.sub_networks.static.obj:
        first = grid.buses_o[0]
        if n.c.sub_networks.static.carrier[grid.name] == "DC" and len(grid.buses_o) > 1:
            msg = (
                f"PyPSA has no power flow for a DC grid with lines, such as '{first}'."
            )
            raise StageFailed(msg)
        generators = grid.c.generators.static
        names = generators.index[generators.active]
        if names.empty:
            helper = f"slack of {first}"
            while helper in n.c.generators.static.index:
                helper += "'"
            helpers[helper] = first
            weights[grid.name] = pd.Series({helper: 1.0}).rename_axis("name")
        elif (dispatch[names].sum(axis=1) > 0).all():
            weights[grid.name] = "p_set"
        else:
            # Without dispatch in some snapshot, such as at night, it is by capacity.
            size = _capacity(generators.loc[names])
            # PyPSA asks for the inactive ones, too.
            weights[grid.name] = size.reindex(generators.index, fill_value=0.0)
    for helper, bus in helpers.items():
        n.add("Generator", helper, bus=bus, p_set=0.0)
    return helpers, weights


def _capacity(generators: pd.DataFrame) -> pd.Series:
    """Return the size of each, or the same for all if nobody knows it.

    A generator for unserved energy often has no limit, and is not to cover the losses.
    """
    for name in ("p_nom_opt", "p_nom"):
        size = generators[name].where(np.isfinite(generators[name]), 0.0)
        if size.sum() > 0:
            return size
    return pd.Series(1.0, generators.index)


def _between(n: pypsa.Network, chosen: Any) -> pd.Index:
    """Return the snapshots from `first` to `last`, or those that are listed."""
    if chosen is None:
        return n.snapshots
    if not isinstance(chosen, Mapping):
        return pd.Index(chosen)
    if unknown := sorted(set(chosen) - {"first", "last"}):
        msg = f"'snapshots' has 'first' and 'last', not {', '.join(unknown)}."
        raise ValueError(msg)
    index = n.snapshots.get_level_values(-1) if n.has_periods else n.snapshots
    times = index.unique()
    ends = [chosen.get(end) for end in ("first", "last")]
    # YAML reads a day as a date, which pandas takes for its first moment only.
    first, last = (str(end) if type(end) is date else end for end in ends)
    kept = times[times.slice_indexer(first, last)]
    return n.snapshots[index.isin(kept)]
