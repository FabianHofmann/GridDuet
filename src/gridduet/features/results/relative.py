"""Values of a chart in relation to something: a share, a change, or per demand."""

from dataclasses import dataclass
from typing import Any, Literal

import pandas as pd

from gridduet.core.grid import ActionError
from gridduet.features.results import units
from gridduet.features.results.cases import Comparison
from gridduet.features.results.metrics import METRICS, MetricInfo, is_sum, weighting_of
from gridduet.features.results.picking import EXCEPT, Where, pick

Per = Literal["total", "reference", "demand"]
CANCELS = ("net_balance", "revenue")
"""What some take is subtracted from what others give, so their sum is about zero."""
NOISE = 1e-9
"""What is left of a sum that cancels out."""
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
) -> Relation:
    """`parts` has the values of all groups and parts, with one column for each case."""
    info = METRICS[metric]
    if per is None:
        return Relation(scale=100.0 if info.unit == "%" else 1.0)
    if not is_sum(info):
        raise ActionError(f"`per` is only for sums, and '{metric}' is none.")
    if per == "demand":
        return per_demand(metric, info, compared, amount, where)
    if metric in CANCELS:
        raise ActionError(
            f"The sum of '{metric}' cancels out, so nothing is a share of it. Try "
            "`energy_balance` or `supply`."
        )
    if metric == "energy_balance":
        # Both sides are shares of all that is supplied.
        parts = parts.clip(lower=0)
    size = parts.abs().sum()
    totals = parts.sum().where(lambda sums: sums.abs() > NOISE * size, 0.0)
    totals = totals.reindex(range(len(compared.cases)))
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


def relations(metric: str) -> list[Per]:
    """What the values of a metric can be shown in relation to."""
    info = METRICS[metric]
    if not is_sum(info):
        return []
    has_demand = info.theme != "Capacity" or metric in LEVELS
    found: list[Per] = [] if metric in CANCELS else ["total", "reference"]
    return [*found, "demand"] if has_demand else found


def per_demand(
    metric: str,
    info: MetricInfo,
    compared: Comparison,
    amount: str,
    where: Where | None,
) -> Relation:
    """The demand is that of the network, also if only a part of it is selected."""
    if "demand" not in relations(metric):
        raise ActionError("`per` demand is only for energy, storage and money.")
    kinds = {
        key: values
        for key, values in (where or {}).items()
        if key.removeprefix(EXCEPT) == "bus_carrier"
    }
    demand, days = {}, {}
    for i, case in enumerate(compared.cases):
        # Weighted like the values that it divides.
        each = [(x.known, x.weight(weighting_of(info))) for x in case.sources]
        demand[i] = sum(
            weight * demand_of(known, info, kinds) for known, weight in each
        )
        days[i] = sum(
            weight * float(known.n.snapshot_weightings.generators.sum()) / 24
            for known, weight in each
        )
    needed = nonzero(pd.Series(demand, dtype=float))
    unit = units.adapt(info.unit, amount)
    if metric in LEVELS and unit == units.ENERGY:
        return Relation(before=needed / pd.Series(days), unit="days of demand")
    if unit == units.ENERGY:
        return Relation(before=needed, scale=100.0, unit="% of demand")
    return Relation(before=needed, unit=f"{unit} per MWh of demand".strip())


def demand_of(known: Any, info: MetricInfo, kinds: Where) -> float:
    """The energy that loads take in one case."""
    used = METRICS["demand" if info.source == "inputs" else "withdrawal"]
    rows = pick(known, used, {**kinds, "type": ["Load"]}, None)
    rows = rows[known.rows.unit.reindex(rows.index) == units.ENERGY]
    return float(getattr(known, used.values).reindex(rows.index).sum())
