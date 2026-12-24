"""Let the agent show something to the human."""

from typing import Annotated

from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.panels import PANELS, RESULTS, PanelName
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Opened, Session

CHOICES = "; ".join(f"{name}: {text}" for name, text in PANELS.items())


@action(summary=lambda s, panel, **_: f"Open the panel '{panel}'")
def open_panel(
    s: Session,
    panel: Annotated[PanelName, Field(description=CHOICES)],
    type: Annotated[
        ComponentType | None, Field(description="Only for the table and the overview")
    ] = None,
    bus: Annotated[str | None, Field(description="Only for the dispatch")] = None,
    snapshot: Annotated[
        int | None,
        Field(
            ge=0,
            description="Number of a snapshot. Moves the views of the results to "
            "that moment. By default they show the whole period.",
        ),
    ] = None,
) -> Opened:
    """Open a panel or chart in the GUI of the human, to show what you talk about.

    Use select as well to highlight components.
    """
    if type is not None and panel not in {"table", "overview"}:
        raise ActionError("`type` is only for the table and the overview.")
    if bus is not None and panel != "dispatch":
        raise ActionError("`bus` is only for the dispatch.")
    if snapshot is not None and panel not in {"dispatch", "statistics"}:
        raise ActionError("`snapshot` is only for the dispatch and the statistics.")
    if panel in RESULTS and s.results is None:
        raise ActionError("There are no results yet. Call optimize first.")
    if s.results is not None:
        if panel == "overview" and type is not None:
            measured = CATALOGUE[type].measure is not None
            if not measured or grid.components(s.results, type).static.empty:
                raise ActionError(f"The overview has no results of the type {type}.")
        if bus is not None:
            grid.require(s.results, "Bus", bus)
        if snapshot is not None and snapshot >= len(s.results.snapshots):
            raise ActionError(f"There are only {len(s.results.snapshots)} snapshots.")
    number = s.opened["id"] + 1 if s.opened else 1
    s.opened = {
        "id": number,
        "panel": panel,
        "type": type,
        "bus": bus,
        "snapshot": snapshot,
    }
    return s.opened
