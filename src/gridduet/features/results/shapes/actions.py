"""Show the shapes of the network on the map, such as bidding zones."""

from contextlib import suppress
from typing import TYPE_CHECKING, Annotated, Any, Literal, TypedDict

from pydantic import Field

from gridduet.core import groups, shapes
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.grid import ActionError, Amount
from gridduet.core.parts import Cases
from gridduet.core.registry import action
from gridduet.core.selection import Selected, refs
from gridduet.core.session import Session, ViewRequest
from gridduet.features.results import analysis
from gridduet.features.results.actions import compared
from gridduet.features.results.analysis import METRICS, Source, Theme
from gridduet.features.results.shapes.outlines import outlines, tints

COLORING = [key for key in METRICS if key != "energy_balance"]
"""The net balance says the same in one number."""
EVERYTHING = 1_000_000

if TYPE_CHECKING:
    ShapeColors = str
else:
    ShapeColors = Literal[("layer", "shape", *COLORING)]

Colors = Annotated[
    ShapeColors,
    Field(
        description="layer: one colour for each layer. shape: another colour than its "
        "neighbours. Or a metric as in get_analysis, such as price or demand"
    ),
]


class Shape(TypedDict):
    name: str
    label: str
    """What it stands for, or its own name."""
    count: int
    """How many components it stands for."""
    value: Amount
    """Of the metric in `colors`, for all at these components."""
    components: list[Selected]
    group: str | None
    """Set if `label` is one of this group, which can then be selected as a whole."""
    tint: int
    """Neighbours have different numbers."""
    geometry: dict[str, Any] | None
    """GeoJSON in degrees, with less detail than the network has."""


class ShapeLayer(TypedDict):
    name: str
    refers_to: str | None
    """What its shapes stand for: components of a type such as Bus, or the buses with a
    label in this column or group, such as country. Null if they stand for nothing."""
    total: int
    shapes: list[Shape]


class ColorChoice(TypedDict):
    key: str
    label: str
    theme: Theme
    source: Source


class Shapes(TypedDict):
    layers: list[ShapeLayer]
    label: str
    """Of the metric in `colors`."""
    unit: str
    choices: list[ColorChoice]
    """The metrics that can colour the shapes now."""


def values_by(s: Session, metric: str, refers_to: str) -> tuple[dict[str, Amount], str]:
    """The metric for each name that shapes can stand for, and its unit."""
    if refers_to == "Bus":
        key = "bus"
    else:
        key = "name" if refers_to in CATALOGUE else refers_to
    info = METRICS[metric]
    here = Cases(networks=[s.document.id])
    rows, _ = compared(s, info.source, None, here, single=True)
    found = analysis.analyze(
        rows,
        s.inputs,
        metric,  # type: ignore[arg-type]
        key,
        None,
        None,
        None,
        EVERYTHING,
    )
    return {g["key"]: g["total"] for g in found["groups"]}, found["unit"]


@action()
def get_shapes(
    s: Session,
    layers: Annotated[
        list[str] | None, Field(description="Names of layers, by default all")
    ] = None,
    colors: Colors = "layer",
    limit: Annotated[int, Field(ge=1, description="Shapes per layer")] = 50,
    with_geometry: Annotated[
        bool,
        Field(
            description="Also the coordinates and all components of each shape, which "
            "is long"
        ),
    ] = False,
) -> Shapes:
    """Get the areas that the network has for its map, such as countries or zones.

    They are in the table `shapes` of PyPSA. A layer has all with the same `type`, such
    as onshore. `component` and `idx` of a shape say what it stands for: `Bus` and the
    name of a bus, or a column of the buses and a label, such as country and DE. If
    `colors` is a metric, each shape has its value. See show_shapes to draw them.
    """
    n = s.inputs
    known = shapes.layers(n)
    require_layers(known, layers)
    regions, custom = shapes.regions_of(n), groups.custom(n)
    found: list[ShapeLayer] = []
    unit = ""
    metric = METRICS.get(colors)
    values: dict[str, dict[str, Amount]] = {}
    for layer in known:
        if layers is not None and layer.name not in layers:
            continue
        refers_to = layer.refers_to
        if metric and refers_to and refers_to not in values:
            values[refers_to] = {}
            # Not every metric knows every column.
            with suppress(ActionError):
                values[refers_to], unit = values_by(s, colors, refers_to)
        members = shapes.stands_for(n, layer, regions)
        rows = layer.rows.head(limit)
        amounts = values.get(refers_to or "", {})
        # An area without any load has a demand of zero, but no price.
        missing: Amount = (
            0.0 if metric and amounts and analysis.is_sum(metric) else None
        )
        labels = [
            str(idx or name) for idx, name in zip(rows.idx, rows.index, strict=True)
        ]
        drawn = outlines(rows.geometry) if with_geometry else [None] * len(rows)
        numbers = tints(drawn, labels) if with_geometry else [0] * len(rows)
        found.append(
            {
                "name": layer.name,
                "refers_to": refers_to,
                "total": len(layer.rows),
                "shapes": [
                    {
                        "name": str(name),
                        "label": label,
                        "count": len(behind := members.get(idx, [])),
                        "value": amounts.get(label, missing) if behind else None,
                        "components": refs(behind) if with_geometry else [],
                        "group": refers_to if refers_to in custom else None,
                        "tint": tint,
                        "geometry": geometry,
                    }
                    for name, idx, label, tint, geometry in zip(
                        rows.index, rows.idx, labels, numbers, drawn, strict=True
                    )
                ],
            }
        )
    sources = {"inputs", *(["results"] if s.results is not None else [])}
    return {
        "layers": found,
        "label": metric.label if metric else "",
        "unit": unit,
        "choices": [
            {
                "key": key,
                "label": METRICS[key].label,
                "theme": METRICS[key].theme,
                "source": METRICS[key].source,
            }
            for key in COLORING
            if METRICS[key].source in sources
        ],
    }


def require_layers(known: list[shapes.Layer], names: list[str] | None) -> None:
    for name in names or []:
        if name not in [layer.name for layer in known]:
            there = ", ".join(layer.name for layer in known) or "none"
            raise ActionError(f"There is no layer '{name}' of shapes, only: {there}.")


def name_shapes(
    s: Session, layers: list[str] | None = None, colors: str | None = None
) -> str:
    if layers is not None and not layers:
        return "Draw no shapes on the map"
    what = f"the shapes {', '.join(layers)}" if layers else "the shapes"
    if colors is None:
        return f"Draw {what} on the map"
    by = METRICS[colors].label.lower() if colors in METRICS else colors
    return f"Colour {what} by {by}"


@action(summary=name_shapes)
def show_shapes(
    s: Session,
    layers: Annotated[
        list[str] | None,
        Field(
            description="Draw only these layers of get_shapes. An empty list draws "
            "none. By default as before, see `shapes` in the view"
        ),
    ] = None,
    colors: Annotated[
        ShapeColors | None,
        Field(
            description="layer, shape, or a metric such as price, demand or "
            "net_balance. By default as before"
        ),
    ] = None,
) -> ViewRequest:
    """Draw areas such as countries or bidding zones on the map, and colour them.

    A metric of the results opens the overview of Output, because the map of Input
    colours by inputs only. At a chosen moment, the price is the one of that moment. If
    layers stand for different things, such as zones and countries, only the one with
    the most areas has the colours.
    """
    known = shapes.layers(s.inputs)
    if not known:
        raise ActionError("This network has no shapes.")
    require_layers(known, layers)
    if colors in METRICS and METRICS[colors].source == "results" and s.results is None:
        raise ActionError("There are no results. Call optimize first.")
    return s.show("show_shapes", layers=layers, colors=colors)
