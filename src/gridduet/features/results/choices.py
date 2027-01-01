"""What the user and the agent can choose from for a chart."""

from collections.abc import Mapping, Sequence
from typing import NotRequired, TypedDict, cast

import pandas as pd
import pypsa

from gridduet.core.groups import COMPOSITE, COMPOSITE_TYPE, KIND
from gridduet.core.parts import Dimension
from gridduet.core.refs import Shown
from gridduet.core.session import Snapshots, snapshots
from gridduet.features.results.facts import Rows
from gridduet.features.results.metrics import (
    BY_COMPOSITE,
    METRICS,
    Metric,
    Source,
    Theme,
    adds_up_over_periods,
    is_sum,
)
from gridduet.features.results.painting import GroupKey, Painter
from gridduet.features.results.picking import groupings, table
from gridduet.features.results.relative import Per, relations
from gridduet.features.results.years import PATHWAY


class Choice(GroupKey):
    components: int


class Grouping(TypedDict):
    key: str
    label: str
    is_place: bool
    """Its groups have a place on the map."""
    is_case: bool
    """It compares runs, scenarios or periods, which are no parts of a sum."""
    values: list[Choice]
    """Empty if there are too many to choose from."""


class MetricChoice(TypedDict):
    key: Metric
    label: str
    theme: Theme
    unit: str
    is_sum: bool
    """Its values can be stacked. Others are means or ratios."""
    over_time: bool
    group_by: str
    """What suits it best."""
    split_by: str | None
    """What suits bars best, if they have the best group. Else, group by it."""
    by_composite: bool
    """Whether a composite has one value of it."""
    adds_up_over_periods: bool
    """Whether the sum of all periods means anything."""
    note: str
    relations: NotRequired[list[Per]]
    """What its values can be shown in relation to."""


class AnalysisChoices(TypedDict):
    metrics: list[MetricChoice]
    groupings: list[Grouping]
    has_prices: bool
    snapshots: Snapshots


def compares_composites(
    networks: Sequence[Rows], metric: str, chosen: Sequence[Shown] | None
) -> bool:
    """Several composites are compared with each other, if the results know any."""
    refs = chosen or []
    are_composites = all(ref.type == COMPOSITE_TYPE for ref in refs)
    is_known = metric in BY_COMPOSITE and COMPOSITE in groupings(networks)
    return len(refs) > 1 and are_composites and is_known


def usual_groups(
    metric: str,
    chart: str,
    group_by: str | None,
    split_by: str | None,
    are_composites: bool = False,
) -> tuple[str, str | None]:
    """How a chart is grouped and split, as far as nothing is chosen.

    The GUI does the same in `usual.ts`.
    """
    info = METRICS[metric]
    if group_by is not None:
        return group_by, split_by
    if chart == "years":
        # A whole balance is always zero.
        is_balance = info.values == "balance"
        return info.split_by or info.group_by if is_balance else PATHWAY, split_by
    if chart == "map":
        return "bus", split_by
    if are_composites and split_by != COMPOSITE:
        return COMPOSITE, split_by
    if chart == "bars" and split_by is None:
        return info.group_by, info.split_by
    if split_by is not None and split_by == info.split_by:
        return info.group_by, split_by
    return info.split_by or info.group_by, split_by


def choices(
    networks: Sequence[Rows],
    colors: pypsa.Network,
    source: Source = "results",
    dimensions: Mapping[Dimension, str] | None = None,
) -> AnalysisChoices:
    names_of = groupings(networks)
    rows = pd.concat([table(each) for each in networks], ignore_index=True)
    regions = {region for each in networks for region in each.regions}
    found: list[Grouping] = []
    for key, label in names_of.items():
        is_place = key == "bus" or key in regions
        counted = rows
        if key not in {"bus_carrier", "bus", *regions}:
            counted = rows[rows.type != "Bus"]
        counts = counted.drop_duplicates(["type", "name", key])[key].value_counts()
        values: list[Choice] = []
        if key not in {"bus", "name", "composite"}:
            if key == KIND:
                counts = counts.drop("", errors="ignore")
            names = [str(name) for name in counts.index]
            values = [
                cast(Choice, {**group, "components": int(count)})
                for group, count in zip(
                    Painter(networks, colors, key)(names), counts, strict=True
                )
            ]
            values.sort(key=lambda value: value["label"].lower())
        found.append(
            {
                "key": key,
                "label": label,
                "is_place": is_place,
                "is_case": False,
                "values": values,
            }
        )
    for dimension, label in (dimensions or {}).items():
        found.append(
            {
                "key": dimension,
                "label": label,
                "is_place": False,
                "is_case": True,
                "values": [],
            }
        )
    return {
        "metrics": [
            {
                "key": cast(Metric, key),
                "label": info.label,
                "theme": info.theme,
                "unit": info.unit,
                "is_sum": is_sum(info),
                "over_time": info.over_time is not None,
                "group_by": info.group_by,
                "split_by": info.split_by,
                "by_composite": key in BY_COMPOSITE,
                "adds_up_over_periods": adds_up_over_periods(info),
                "note": info.note,
                "relations": relations(key),
            }
            for key, info in METRICS.items()
            if info.source == source
        ],
        "groupings": found,
        "has_prices": any(each.has_prices for each in networks),
        "snapshots": snapshots(networks[0].n),
    }
