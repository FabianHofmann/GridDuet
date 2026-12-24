"""Read the results of the last run."""

from typing import Annotated, cast

import pypsa
from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import ComponentType
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session
from pypsa_gui.features.results import statistics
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
    results = s.results if step is None else s.step_results.get(step)
    if results is None and step is not None:
        raise ActionError(f"There are no results of a step '{step}'.")
    if results is None:
        raise ActionError("There are no results. Call optimize first.")
    return results, {
        "outdated": s.results_outdated,
        "objective": grid.to_json(results.objective),
    }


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
    return cast(Statistics, head | statistics.statistics(results, s.network))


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
        results, s.network, bus, bus_carrier, start, count, points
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
