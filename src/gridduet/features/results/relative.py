"""Values of a chart in relation to something: a share, a change, or per demand."""

from dataclasses import dataclass
from typing import Any, Literal

import pandas as pd

from gridduet.core.grid import ActionError
from gridduet.core.refs import Shown
from gridduet.features.results import units
from gridduet.features.results.cases import Comparison
from gridduet.features.results.metrics import METRICS, MetricInfo, is_sum
from gridduet.features.results.picking import EXCEPT, Where, pick

Per = Literal["total", "reference", "demand"]
BALANCES = ("energy_balance", "net_balance")
"""Their sum is about zero, so a share is one of all that is supplied."""
LEVELS = ("stored_energy", "storage_capacity", "installed_storage")


@dataclass(frozen=True)
class Relation:
    """What to divide by, with one number for each case."""

    before: pd.Series | None = None
    """Applied before the cases are subtracted from each other."""
    after: pd.Series | None = None
    scale: float = 1.0
    unit: str | None = None
    """None for that of the statistic."""

    def prepare(self, values: pd.DataFrame) -> pd.DataFrame:
        return values if self.before is None else values.div(self.before, axis=1)

    def finish(self, values: pd.DataFrame) -> pd.DataFrame:
        if self.after is not None:
            values = values.div(self.after.reindex(values.columns), axis=1)
        return values * self.scale


def relation(
    per: Per | None,
    metric: str,
    compared: Comparison,
    parts: pd.DataFrame,
    amount: str,
    where: Where | None,
    chosen: list[Shown] | None,
) -> Relation:
    """`parts` has the values of all groups and parts, with one column for each case."""
    info = METRICS[metric]
    if per is None:
        return Relation(scale=100.0 if info.unit == "%" else 1.0)
    if not is_sum(info):
        raise ActionError(f"`per` is only for sums, and '{metric}' is none.")
    if per == "demand":
        return per_demand(metric, info, compared, amount, where, chosen)
    if metric in BALANCES:
        parts = parts.clip(lower=0)
    totals = parts.sum().reindex(range(len(compared.cases)))
    if per == "total":
        return Relation(before=nonzero(totals), scale=100.0, unit="%")
    if compared.difference is None:
        raise ActionError("With `per` reference, choose a `difference` in the cases.")
    # A case without a reference is not shown.
    references = [compared.reference(i) for i in compared.shown]
    first = totals.reindex(references).set_axis(compared.shown)
    return Relation(after=nonzero(first).abs(), scale=100.0, unit="%")


def nonzero(totals: pd.Series) -> pd.Series:
    if not (totals.fillna(0) != 0).any():
        raise ActionError("The total is zero, so there is nothing to divide by.")
    return totals.where(totals != 0)


def has_demand(metric: str) -> bool:
    """Whether the metric can be compared with the energy that is needed."""
    info = METRICS[metric]
    return is_sum(info) and (info.theme != "Capacity" or metric in LEVELS)


def per_demand(
    metric: str,
    info: MetricInfo,
    compared: Comparison,
    amount: str,
    where: Where | None,
    chosen: list[Shown] | None,
) -> Relation:
    if not has_demand(metric):
        raise ActionError("`per` demand is only for energy, storage and money.")
    kinds = {
        key: values
        for key, values in (where or {}).items()
        if key.removeprefix(EXCEPT) == "bus_carrier"
    }
    totals = {}
    for i, case in enumerate(compared.cases):
        totals[i] = sum(
            source.weight("years")
            * demand_of(source.known, info, kinds, compared, chosen)
            for source in case.sources
        )
    demand = nonzero(pd.Series(totals, dtype=float))
    unit = units.adapt(info.unit, amount)
    if metric in LEVELS and unit == units.ENERGY:
        n = compared.known.n
        days = float(n.snapshot_weightings.generators.sum()) / 24
        return Relation(before=demand, scale=days, unit="days of demand")
    if unit == units.ENERGY:
        return Relation(before=demand, scale=100.0, unit="% of demand")
    return Relation(before=demand, unit=f"{unit} per MWh of demand".strip())


def demand_of(
    known: Any,
    info: MetricInfo,
    kinds: Where,
    compared: Comparison,
    chosen: list[Shown] | None,
) -> float:
    """The energy that loads take in one case."""
    used = METRICS["demand" if info.source == "inputs" else "withdrawal"]
    loads = {**kinds, "type": ["Load"]}
    rows = pick(known, used, loads, compared.chosen_in(known, chosen))
    rows = rows[known.rows.unit.reindex(rows.index) == units.ENERGY]
    return float(getattr(known, used.values).reindex(rows.index).sum())
