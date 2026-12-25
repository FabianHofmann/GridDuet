"""Let the agent show something to the human, as the human can do with the mouse."""

from typing import Annotated, Literal

from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.panels import BOTTOM, PANELS, RESULTS, Drawing, PanelName
from pypsa_gui.core.refs import Ref, label
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session, ViewRequest

CHOICES = "; ".join(f"{name}: {text}" for name, text in PANELS.items())


@action(summary=lambda s, panel, **_: f"Open the panel '{panel}'")
def open_panel(
    s: Session,
    panel: Annotated[PanelName, Field(description=CHOICES)],
    type: Annotated[
        ComponentType | None, Field(description="Only for the overview")
    ] = None,
    size: Annotated[
        Literal["folded", "normal", "tall"] | None,
        Field(description="Only for log, solver and terminal. `folded` hides them"),
    ] = None,
) -> ViewRequest:
    """Open a panel in the GUI of the human.

    The views have two groups: Input with the network, as a schematic or a map, the
    table, composites and constraints, and Output with overview, dispatch and statistics.
    To show results on the map, use show_dispatch. To highlight components, use select.
    """
    if type is not None and panel != "overview":
        raise ActionError("`type` is only for the overview.")
    if size is not None and panel not in BOTTOM:
        raise ActionError(f"`size` is only for {', '.join(sorted(BOTTOM))}.")
    if panel == "proposal" and s.proposal is None:
        raise ActionError("There are no proposed changes.")
    if panel in RESULTS and s.results is None:
        raise ActionError("There are no results yet. Call optimize first.")
    if type is not None and s.results is not None:
        measured = CATALOGUE[type].measure is not None
        if not measured or grid.components(s.results, type).static.empty:
            raise ActionError(f"The overview has no results of the type {type}.")
    return s.show("open_panel", panel=panel, type=type, size=size)


def require_attributes(s: Session, type: ComponentType, names: list[str]) -> None:
    known = {attribute["name"] for attribute in grid.describe(s.network, type)}
    unknown = [name for name in names if name not in known]
    if unknown:
        raise ActionError(f"{type} has no attribute '{unknown[0]}'. See describe_type.")


def require_drawn(s: Session, type: ComponentType, name: str) -> None:
    """The views also draw what is only proposed."""
    draft = s.proposal.network if s.proposal else None
    if draft is None or name not in grid.names(draft, type):
        grid.require(s.network, type, name)


@action(summary=lambda s, type, **_: f"Show the table of {CATALOGUE[type].plural}")
def show_table(
    s: Session,
    type: ComponentType,
    filter: Annotated[
        str, Field(description="Only rows with this text in name, bus or carrier")
    ] = "",
    sort_by: Annotated[str | None, Field(description="An attribute, or name")] = None,
    descending: bool = False,
    columns: Annotated[
        list[str] | None, Field(description="Attributes beside the usual ones")
    ] = None,
) -> ViewRequest:
    """Show the inputs of all components of a type to the human, like a spreadsheet."""
    columns = columns or []
    if sort_by is not None and sort_by not in {"name", *columns}:
        columns = [*columns, sort_by]
    require_attributes(s, type, columns)
    return s.show(
        "show_table",
        type=type,
        filter=filter,
        sort_by=sort_by,
        descending=descending,
        columns=columns,
    )


@action(summary=lambda s, type, name, attribute: f"Show {attribute} of {type} '{name}'")
def show_time_series(
    s: Session, type: ComponentType, name: str, attribute: str
) -> ViewRequest:
    """Open an input over time in the editor of the human, with a chart."""
    grid.require(s.network, type, name)
    require_attributes(s, type, [attribute])
    varies = {a["name"] for a in grid.describe(s.network, type) if a["time_series"]}
    if attribute not in varies:
        raise ActionError(f"'{attribute}' of a {type} cannot change over time.")
    return s.show("show_time_series", type=type, name=name, attribute=attribute)


@action(
    summary=lambda s, components=None, zoom=None, **_: (
        f"Look at {label(components)}"
        if components
        else f"Zoom {'in' if zoom > 1 else 'out'}"
        if zoom
        else "Look at the whole network"
    )
)
def look_at(
    s: Session,
    components: Annotated[
        list[Ref] | None, Field(description="By default the whole network")
    ] = None,
    zoom: Annotated[
        float | None,
        Field(
            gt=0,
            le=100,
            description="2 is twice as close, 0.5 half as close. Without components, "
            "this changes the current view",
        ),
    ] = None,
    drawing: Annotated[
        Drawing | None, Field(description="By default the one that is open")
    ] = None,
) -> ViewRequest:
    """Move and zoom the map or the schematic, so that these components fill it.

    Without arguments, it shows the whole network. It does not select anything.
    """
    for c in components or []:
        require_drawn(s, c.type, c.name)
        if c.type == "Carrier":
            raise ActionError("A carrier has no place.")
    refs = [{"type": c.type, "name": c.name} for c in components or []]
    return s.show("look_at", components=refs, zoom=zoom, drawing=drawing)


@action(
    summary=lambda s, bus, side, beside: (
        f"Put '{bus}' {side} '{beside}' in the schematic"
    )
)
def place_in_schematic(
    s: Session,
    bus: str,
    side: Literal["left of", "right of", "above", "below"],
    beside: Annotated[str, Field(description="Another bus")],
) -> ViewRequest:
    """Move a bus in the schematic. This changes only the drawing, not the network."""
    require_drawn(s, "Bus", bus)
    require_drawn(s, "Bus", beside)
    if bus == beside:
        raise ActionError("Give two different buses.")
    return s.show("place_in_schematic", bus=bus, side=side, beside=beside)
