"""Read the results of the last run."""

from typing import Annotated, cast

import pypsa
from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import ComponentType
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.refs import Ref
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Selected, Session
from pypsa_gui.features.results import analysis, statistics
from pypsa_gui.features.results.analysis import (
    Analysis,
    AnalysisChoices,
    AnalysisOverTime,
    DayPattern,
    Metric,
)
from pypsa_gui.features.results.statistics import Dispatch, SnapshotState, Statistics
from pypsa_gui.features.results.tables import (
    Head,
    ResultSeries,
    ResultTables,
    result_series,
    result_tables,
)

Step = Annotated[
    str | None, Field(description="Step of the last run, by default the last one")
]


def solved(s: Session, step: str | None) -> tuple[pypsa.Network, Head]:
    results = s.solved if step is None else s.step_results.get(step)
    if results is None and step is not None:
        raise ActionError(f"There are no results of a step '{step}'.")
    if results is None:
        raise ActionError("There are no results. Call optimize first.")
    head: Head = {
        "outdated": s.results_outdated,
        "objective": grid.to_json(results.objective),
    }
    return s.shown_results(results), head


@action()
def get_results(
    s: Session,
    type: ComponentType | None = None,
    name: str | None = None,
    limit: Annotated[int, Field(ge=1)] = 50,
    step: Step = None,
) -> ResultTables | ResultSeries:
    """Get the results of the last optimization.

    Without arguments: objective and one table per component type, at most `limit`
    rows each. With `type` and `name`: the time series of that component.
    `outdated` is true if the network changed since.
    """
    if (type is None) != (name is None):
        raise ActionError("Give both `type` and `name`, or neither.")
    results, head = solved(s, step)
    if type is not None and name is not None:
        return cast(ResultSeries, head | result_series(results, type, name))
    return cast(ResultTables, head | {"tables": result_tables(results, limit)})


@action()
def get_statistics(s: Session, step: Step = None) -> Statistics:
    """Sum up the last optimization by carrier: start here to explain a result.

    Gives capacities, energy, curtailment, costs and market values of each carrier,
    and the mean price for each kind of bus. `total_cost` includes the capital cost of
    existing capacity, which the objective leaves out.
    """
    results, head = solved(s, step)
    return cast(Statistics, head | statistics.statistics(results, s.inputs))


@action()
def get_dispatch(
    s: Session,
    bus: Annotated[
        str | None, Field(description="Only this bus, by default the whole network")
    ] = None,
    bus_carrier: Annotated[
        str | None, Field(description="By default the one with the highest demand")
    ] = None,
    start: Annotated[int, Field(ge=0, description="Number of a snapshot")] = 0,
    count: Annotated[int | None, Field(ge=1)] = None,
    points: Annotated[
        int, Field(ge=1, le=1000, description="Average more snapshots to this many")
    ] = 24,
    step: Step = None,
) -> Dispatch:
    """Get supply by carrier, demand and price over time, in MW and per MWh."""
    results, head = solved(s, step)
    found = statistics.dispatch(
        results, s.inputs, bus, bus_carrier, start, count, points
    )
    return cast(Dispatch, head | found)


@action()
def get_snapshot(
    s: Session,
    index: Annotated[int, Field(ge=0, description="Number of the snapshot")],
    limit: Annotated[int, Field(ge=1)] = 20,
    step: Step = None,
) -> SnapshotState:
    """Get flows and prices at one moment, the highest loadings and prices first."""
    results, head = solved(s, step)
    return cast(SnapshotState, head | statistics.snapshot_state(results, index, limit))


Where = Annotated[
    dict[str, list[str]] | None,
    Field(
        description="Keep only these groups, for example "
        '{"bus_carrier": ["AC"], "carrier": ["wind", "solar"]}. The keys are those '
        "that `group_by` takes. Group by one of them to see its values"
    ),
]
Chosen = Annotated[
    list[Ref] | None,
    Field(description="Only these components. A bus stands for everything at it"),
]
GroupBy = Annotated[
    str,
    Field(
        description="carrier, type, bus_carrier, bus, name, or a column of the "
        "buses that groups them, such as country"
    ),
]


@action(human_only=True)
def get_analysis_choices(s: Session, step: Step = None) -> AnalysisChoices:
    """List what get_analysis can show: metrics, groupings and values to filter by."""
    results, _ = solved(s, step)
    return analysis.choices(results, s.inputs)


@action()
def get_analysis(
    s: Session,
    metric: Metric,
    group_by: GroupBy = "carrier",
    split_by: Annotated[
        str | None, Field(description="Split each group further, like `group_by`")
    ] = None,
    where: Where = None,
    components: Chosen = None,
    limit: Annotated[
        int, Field(ge=1, description="Sum up all but the largest groups")
    ] = 20,
    step: Step = None,
) -> Analysis:
    """Compare a statistic between groups, such as costs by country and carrier.

    Energy of different kinds of bus, such as AC and heat, is added up unless `where`
    names one `bus_carrier`. Lines and transformers count in supply, withdrawal and
    capacities only if `where` names their `type`.
    """
    results, head = solved(s, step)
    found = analysis.analyze(
        results, s.inputs, metric, group_by, split_by, where, components, limit
    )
    return cast(Analysis, head | found)


@action()
def get_analysis_over_time(
    s: Session,
    metric: Metric,
    split_by: GroupBy = "carrier",
    where: Where = None,
    components: Chosen = None,
    start: Annotated[int, Field(ge=0, description="Number of a snapshot")] = 0,
    count: Annotated[int | None, Field(ge=1)] = None,
    points: Annotated[
        int, Field(ge=1, le=1000, description="Average more snapshots to this many")
    ] = 24,
    sort: Annotated[
        bool, Field(description="Duration curves: each part from high to low")
    ] = False,
    step: Step = None,
) -> AnalysisOverTime:
    """Follow energy_balance, supply, withdrawal, stored_energy or price over time."""
    results, head = solved(s, step)
    found = analysis.over_time(
        results,
        s.inputs,
        metric,
        split_by,
        where,
        components,
        start,
        count,
        points,
        sort,
    )
    return cast(AnalysisOverTime, head | found)


@action(human_only=True)
def get_day_pattern(
    s: Session,
    metric: Metric,
    split_by: GroupBy = "carrier",
    part: Annotated[
        str | None, Field(description="Key of one part, by default the largest")
    ] = None,
    where: Where = None,
    components: Chosen = None,
    columns: Annotated[
        int, Field(ge=1, le=400, description="Average more days to this many")
    ] = 12,
    step: Step = None,
) -> DayPattern:
    """Show how one part changes over the day and the year: rows are times of day."""
    results, head = solved(s, step)
    found = analysis.day_pattern(
        results, s.inputs, metric, split_by, part, where, components, columns
    )
    return cast(DayPattern, head | found)


@action(human_only=True)
def find_result_components(
    s: Session,
    where: Where = None,
    metric: Annotated[
        Metric | None, Field(description="Only components that have this metric")
    ] = None,
    components: Chosen = None,
    groups: Annotated[
        dict[str, list[str]] | None,
        Field(description="The groups of the chart, by what it is grouped by"),
    ] = None,
    step: Step = None,
) -> list[Selected]:
    """Find the components behind a group of an analysis, for example to select them."""
    results, _ = solved(s, step)
    return analysis.members(results, metric, where, components, groups)
