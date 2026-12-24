"""Read the results of the last run."""

from typing import Annotated, cast

from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import ComponentType
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session
from pypsa_gui.features.results.tables import (
    Head,
    ResultSeries,
    ResultTables,
    result_series,
    result_tables,
)


@action()
def get_results(
    s: Session,
    type: ComponentType | None = None,
    name: str | None = None,
    limit: Annotated[int, Field(ge=1)] = 50,
    step: Annotated[
        str | None, Field(description="Step of the last run, by default the last one")
    ] = None,
) -> ResultTables | ResultSeries:
    """Get the results of the last optimization.

    Without arguments: objective and one table per component type, at most `limit`
    rows each. With `type` and `name`: the time series of that component.
    `outdated` is true if the network changed since.
    """
    results = s.results if step is None else s.step_results.get(step)
    if results is None and step is not None:
        raise ActionError(f"There are no results of a step '{step}'.")
    if results is None:
        raise ActionError("There are no results. Call optimize first.")
    if (type is None) != (name is None):
        raise ActionError("Give both `type` and `name`, or neither.")
    head: Head = {
        "outdated": s.results_outdated,
        "objective": grid.to_json(results.objective),
    }
    if type is not None and name is not None:
        return cast(ResultSeries, head | result_series(results, type, name))
    return cast(ResultTables, head | {"tables": result_tables(results, limit)})
