"""Let the agent show something to the human, as the human can do with the mouse."""

from typing import Annotated, Literal

from pydantic import Field

from gridduet.core import grid, groups
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import ActionError
from gridduet.core.panels import (
    BOTTOM,
    CONTENT,
    DRAWN,
    FOLDED,
    LEFT,
    PANELS,
    RESULTS,
    Drawing,
    PanelName,
)
from gridduet.core.refs import Shown, label
from gridduet.core.registry import action
from gridduet.core.session import Session, ViewRequest

CHOICES = "; ".join(f"{name}: {text}" for name, text in PANELS.items())


@action(
    summary=lambda s, panel, **_: f"Open the panel '{panel}'",
    shows=lambda panel, **_: CONTENT.get(panel),
)
def open_panel(
    s: Session,
    panel: Annotated[PanelName, Field(description=CHOICES)],
    size: Annotated[
        Literal["folded", "normal", "tall"] | None,
        Field(
            description="Only for log, solver and terminal, and for the panels on the "
            "left and on the right (agent), which cannot be `tall`. `folded` hides "
            "them, and any other request opens them. See `left`, `right` and `bottom` "
            "in the view"
        ),
    ] = None,
    drawing_share: Annotated[
        Annotated[float, Field(ge=0.15, le=0.85)] | Literal["usual"] | None,
        Field(
            description="Only for map, schematic and overview: how much of the height "
            "the network gets, above the numbers. `usual` lets the app choose again",
        ),
    ] = None,
    left_width: Annotated[
        Annotated[int, Field(ge=200, le=480)] | Literal["usual"] | None,
        Field(description="Only for the panel on the left: its width in pixels"),
    ] = None,
) -> ViewRequest:
    """Open a panel in the GUI of the human.

    The views have two groups: Input with its Overview, as a map or a schematic,
    statistics of the inputs, the components in a table, composites, and the setup of
    the optimization with its constraints. Output has the overview, the statistics of
    the results, what changes between two cases, and the report.
    The human first sees the map, or the schematic if no bus has coordinates in degrees
    at the start.
    To show results on the map, use show_overview. To highlight components, use select.
    """
    if size is not None and panel not in FOLDED:
        raise ActionError(f"`size` is only for {', '.join(sorted(FOLDED))}.")
    if size == "tall" and panel not in BOTTOM:
        raise ActionError("Only a panel at the bottom can be tall.")
    if panel == "proposal" and s.proposal is None:
        raise ActionError("There are no proposed changes.")
    if panel in RESULTS and s.results is None:
        raise ActionError("There are no results yet. Call optimize first.")
    if drawing_share is not None and panel not in DRAWN:
        raise ActionError(f"`drawing_share` is only for {', '.join(sorted(DRAWN))}.")
    if left_width is not None and (panel not in LEFT or size == "folded"):
        raise ActionError(f"`left_width` is only for {', '.join(sorted(LEFT))}, open.")
    return s.show(
        "open_panel",
        panel=panel,
        size=size,
        drawing_share=drawing_share,
        left_width=left_width,
    )


@action(
    summary=lambda s, theme: (
        "Follow the system in light or dark"
        if theme == "system"
        else f"Make the GUI {theme}"
    )
)
def set_theme(
    s: Session,
    theme: Annotated[
        Literal["light", "dark", "system"],
        Field(description="`system` follows the computer of the human"),
    ],
) -> ViewRequest:
    """Make the GUI of the human light or dark. This changes only its colours.

    `theme` in the view of get_state is what is chosen, and if the GUI is dark now.
    """
    return s.show("set_theme", theme=theme)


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


def require_drawn_composite(s: Session, name: str) -> None:
    if s.proposal is None or name not in groups.instances(s.proposal.network):
        groups.require_composite(s.network, name)


@action(
    summary=lambda s, type, **_: f"Show the table of {CATALOGUE[type].plural}",
    shows=lambda **_: "inputs",
)
def show_table(
    s: Session,
    type: ComponentType,
    filter: Annotated[
        str,
        Field(
            description="Only rows with this text in name, bus, carrier or composite"
        ),
    ] = "",
    sort_by: Annotated[
        str | None, Field(description="An attribute, name, or composite")
    ] = None,
    descending: bool = False,
    columns: Annotated[
        list[str] | None, Field(description="Attributes beside the usual ones")
    ] = None,
) -> ViewRequest:
    """Show the inputs of all components of a type to the human, like a spreadsheet.

    It is the tab Components in Input.
    """
    columns = columns or []
    if sort_by is not None and sort_by not in {"name", groups.COMPOSITE, *columns}:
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


@action(
    summary=lambda s, type, name, attribute: f"Show {attribute} of {type} '{name}'",
    shows=lambda **_: "inputs",
)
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


def name_look(
    s: Session,
    components: list[Shown] | None = None,
    zoom: float | None = None,
    carriers: list[str] | None = None,
    open_composites: list[str] | Literal["all"] | None = None,
    **_: object,
) -> str:
    if components:
        return f"Look at {label(components)}"
    if carriers:
        return f"Draw only {', '.join(carriers)}"
    if open_composites == "all":
        return "Draw all composites with their parts"
    if open_composites:
        return f"Draw {', '.join(open_composites)} with all parts"
    if open_composites is not None:
        return "Draw each composite as one element"
    if zoom:
        return f"Zoom {'in' if zoom > 1 else 'out'}"
    return "Look at the whole network"


def require_carriers(s: Session, carriers: list[str]) -> None:
    drafts = [s.proposal.network] if s.proposal else []
    known = {str(x) for n in [s.network, *drafts] for x in n.buses.carrier}
    for carrier in carriers:
        if carrier not in known:
            names = ", ".join(sorted(known))
            raise ActionError(f"No bus has the carrier '{carrier}', only: {names}.")


@action(summary=name_look)
def look_at(
    s: Session,
    components: Annotated[
        list[Shown] | None,
        Field(
            description="By default the whole network. A composite has the type "
            "`Composite`"
        ),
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
    carriers: Annotated[
        list[str] | None,
        Field(
            description="Draw only buses with these energy carriers, and what is at or "
            "between them, on the map, in the schematic and in the overview. An "
            "empty list draws all. By default as before, see `carriers` in the view"
        ),
    ] = None,
    open_composites: Annotated[
        list[str] | Literal["all"] | None,
        Field(
            description="Draw these composites with all of their parts, and each other "
            "one as a single element. An empty list folds all. By default as before, "
            "see `open_composites` in the view"
        ),
    ] = None,
) -> ViewRequest:
    """Move and zoom the map or the schematic, so that these components fill it.

    Without arguments, it shows the whole network. It does not select anything. In a
    network with many sectors, `carriers` keeps the drawing readable. If components are
    not drawn because of their energy carrier, it is drawn as well. A composite is one
    element at first. To look at one of its parts opens it.
    """
    require_carriers(s, carriers or [])
    if open_composites is not None and open_composites != "all":
        for name in open_composites:
            require_drawn_composite(s, name)
    for c in components or []:
        if c.type == "Composite":
            require_drawn_composite(s, c.name)
            continue
        require_drawn(s, c.type, c.name)
        if c.type == "Carrier":
            raise ActionError("A carrier has no place.")
    refs = [{"type": c.type, "name": c.name} for c in components or []]
    return s.show(
        "look_at",
        components=refs,
        zoom=zoom,
        drawing=drawing,
        carriers=carriers,
        open_composites=open_composites,
    )


@action(
    summary=lambda s, bus, side, beside: (
        f"Put '{bus}' {side} '{beside}' in the schematic"
    )
)
def place_in_schematic(
    s: Session,
    bus: Annotated[
        str, Field(description="Or a composite with a card or a frame of its own")
    ],
    side: Literal["left of", "right of", "above", "below"],
    beside: Annotated[str, Field(description="Another one")],
) -> ViewRequest:
    """Move a bus in the schematic. This changes only the drawing, not the network."""
    drafts = [s.proposal.network] if s.proposal else []
    for name in (bus, beside):
        if not any(name in groups.instances(n) for n in [s.network, *drafts]):
            require_drawn(s, "Bus", name)
    if bus == beside:
        raise ActionError("Give two different buses.")
    return s.show("place_in_schematic", bus=bus, side=side, beside=beside)
