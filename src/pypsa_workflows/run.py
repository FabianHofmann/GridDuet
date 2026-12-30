"""What a stage can run."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, Literal

import pandas as pd
import pypsa

if TYPE_CHECKING:
    from pypsa_workflows.workflow import Stage

Runner = Callable[[pypsa.Network, "Stage", pd.Index], str]
"""Changes the given network and returns a message, or raises `StageFailed`.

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


def optimize(n: pypsa.Network, stage: Stage, snapshots: pd.Index) -> str:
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
    return f"Objective: {n.objective:,.2f}"


def power_flow(n: pypsa.Network, stage: Stage, snapshots: pd.Index) -> str:
    """Solve the non-linear power flow for the solved snapshots of the stage before.

    `options` are arguments of ``n.pf``. By default, all generators of a grid share its
    losses, in proportion to their dispatch.
    """
    options: dict[str, Any] = {"distribute_slack": True, **stage.options}
    chosen = options.pop("snapshots", None)
    wanted = snapshots if chosen is None else _between(n, chosen)
    if _fill_set_points(n):
        msg = "No generator has a dispatch. Hand over `p` from an optimization."
        raise StageFailed(msg)
    helpers, weights = _slack(n, wanted)
    if options["distribute_slack"]:
        options.setdefault("slack_weights", weights)
    found = n.pf(wanted, **options)
    missing = n.c.generators.dynamic.p[list(helpers)].abs().max()
    n.remove("Generator", list(helpers))
    converged = found["converged"]
    if isinstance(converged, pd.DataFrame):
        converged = converged.all(axis=1)
    count, every = int(converged.sum()), len(converged)
    if count == 0:
        msg = "The power flow did not converge in any snapshot."
        raise StageFailed(msg)
    message = f"Converged in {count if count < every else 'all'}"
    message += f" of {every} snapshots" if count < every else f" {every} snapshots"
    for helper, power in missing.items():
        if power > NO_BALANCE:
            message += (
                f". '{helpers[helper]}' is out of balance by up to {power:,.1f} MW"
            )
    return message


NO_BALANCE = 0.1
"""In MW. Less comes from the tolerance of the solver."""


def _fill_set_points(n: pypsa.Network) -> bool:
    """Let what has no set point stand still. Returns whether no generator has one.

    PyPSA says so with NaN, which would spread to the results.
    """
    is_idle = True
    for component in ("Generator", "StorageUnit", "Store", "Link", "Process"):
        c = n.components[component]
        if c.static.empty:
            continue
        given = n.get_switchable_as_dense(component, "p_set")
        if component == "Generator":
            is_idle = bool(given.isna().all(axis=None))
        if (gaps := given.columns[given.isna().any()]).size:
            series = c.dynamic["p_set"].drop(columns=gaps, errors="ignore")
            c.dynamic["p_set"] = series.join(given[gaps].fillna(0.0))
    return is_idle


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
        generators = grid.c.generators.static
        names = generators.index[generators.active]
        if names.empty:
            bus = grid.buses_o[0]
            helper = f"slack of {bus}"
            while helper in n.c.generators.static.index:
                helper += "'"
            helpers[helper] = bus
            weights[grid.name] = {helper: 1.0}
        elif (dispatch[names].sum(axis=1) > 0).all():
            weights[grid.name] = "p_set"
        else:
            # Without dispatch in some snapshot, such as at night, it is by capacity.
            capacity = generators.p_nom_opt[names]
            if capacity.sum() <= 0:
                capacity = generators.p_nom[names]
            if capacity.sum() <= 0:
                capacity = capacity + 1.0
            weights[grid.name] = capacity
    for helper, bus in helpers.items():
        n.add("Generator", helper, bus=bus, p_set=0.0)
    return helpers, weights


RUNNERS: Mapping[str, Runner] = {"optimize": optimize, "power_flow": power_flow}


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
