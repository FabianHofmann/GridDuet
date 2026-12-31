"""Show the shapes of the network on the map, such as bidding zones."""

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
from gridduet.features.results.metrics import LIMIT_PRICE, METRICS, Source, Theme
from gridduet.features.results.painting import without_drawing
from gridduet.features.results.shapes.outlines import outlines, tints

NO_COLORS = {"energy_balance", "net_balance", LIMIT_PRICE}
"""With its lines and links, each area is balanced. A limit has no place."""
COLORING = [key for key in METRICS if key not in NO_COLORS]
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
    """Of the metric in `colors`, for all at these components. Null without any."""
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
    references: list[str]
    """What areas can be created for: Bus, or a column or group of the buses."""
    carriers: list[str]
    """The energy carriers of the buses that can have one."""


def values_by(
    s: Session,
    metric: Any,
    layer: shapes.Layer,
    members: dict[str, list[groups.Member]],
    snapshot: int | None,
) -> tuple[dict[str, Amount], str]:
    """The metric for each name that shapes stand for, and its unit."""
    info = METRICS[metric]
    here = Cases(networks=[s.document.id])
    rows, _ = compared(s, info.source, None, here, single=True)

    def analyze(key: str, regions: dict[str, str] | None = None) -> Any:
        return analysis.analyze(
            rows, s.inputs, metric, key, None, None, None, EVERYTHING, regions
        )

    refers_to = layer.refers_to
    is_other = refers_to in CATALOGUE and refers_to != "Bus"
    found = analyze("name" if is_other else "bus")
    values = {g["key"]: g["total"] for g in found["groups"]}
    if snapshot is not None:
        values = prices_at(s, values, snapshot)
        return {
            name: sum(known) / len(known)
            for name, behind in members.items()
            if (known := [values[bus] for _, bus in behind if bus in values])
        }, found["unit"]
    if refers_to not in CATALOGUE:
        # Not grouped by the column, because the statistics leave out columns with one
        # label or with one for each bus, and groups that are inside others.
        label_of = {bus: name for name, behind in members.items() for _, bus in behind}
        found = analyze("bus", label_of)
        values = {g["key"]: g["total"] for g in found["groups"]}
    return values, found["unit"]


def prices_at(s: Session, known: dict[str, Amount], snapshot: int) -> dict[str, Any]:
    """The prices at one moment, of the buses that have the same unit."""
    assert s.results is not None
    series = s.results.c.buses.dynamic["marginal_price"]
    if snapshot >= len(series):
        raise ActionError(f"There are only {len(series)} snapshots.")
    now = series.iloc[snapshot].dropna()
    return {str(bus): float(value) for bus, value in now.items() if bus in known}


def tell_shapes(s: Session, answer: Any) -> Any:
    """What can colour them is in show_shapes already."""
    told = {k: v for k, v in without_drawing(s, answer).items() if k != "choices"}
    layers = [
        {
            **layer,
            "shapes": [
                {k: v for k, v in shape.items() if k != "tint"}
                for shape in layer["shapes"]
            ],
        }
        for layer in told["layers"]
    ]
    return {**told, "layers": layers}


@action(tell=tell_shapes)
def get_shapes(
    s: Session,
    layers: Annotated[
        list[str] | None, Field(description="Names of layers, by default all")
    ] = None,
    colors: Colors = "layer",
    snapshot: Annotated[
        int | None,
        Field(ge=0, description="Only for the price: number of a snapshot"),
    ] = None,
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
    if snapshot is not None and colors != "price":
        raise ActionError("`snapshot` is only for the colours `price`.")
    regions, custom = shapes.regions_of(n), groups.custom(n)
    found: list[ShapeLayer] = []
    unit = ""
    metric = METRICS.get(colors)
    for layer in known:
        if layers is not None and layer.name not in layers:
            continue
        refers_to = layer.refers_to
        members = shapes.stands_for(n, layer, regions)
        amounts: dict[str, Amount] = {}
        if metric and members:
            amounts, unit = values_by(s, colors, layer, members, snapshot)
        rows = layer.rows.head(limit)
        labels = [
            str(idx or name) for idx, name in zip(rows.idx, rows.index, strict=True)
        ]
        drawn = outlines(rows.geometry) if with_geometry else [None] * len(rows)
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
                        "value": amounts.get(idx) if behind else None,
                        "components": refs(behind) if with_geometry else [],
                        "group": refers_to if refers_to in custom else None,
                        "tint": 0,
                        "geometry": geometry,
                    }
                    for name, idx, label, geometry in zip(
                        rows.index, rows.idx, labels, drawn, strict=True
                    )
                ],
            }
        )
    if with_geometry:
        give_tints(found)
    buses = shapes.outer_buses(n)
    placed = buses[shapes.has_place(buses[["x", "y"]])]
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
        "references": ["Bus", *regions],
        "carriers": [str(x) for x in placed.carrier.dropna().unique() if x],
    }


def give_tints(layers: list[ShapeLayer]) -> None:
    """Together for all that stand for the same, such as countries and their seas."""
    for refers_to in {layer["refers_to"] for layer in layers}:
        own = [
            x
            for each in layers
            if each["refers_to"] == refers_to
            for x in each["shapes"]
        ]
        numbers = tints([x["geometry"] for x in own], [x["label"] for x in own])
        for shape, number in zip(own, numbers, strict=True):
            shape["tint"] = number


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


@action(
    summary=name_shapes,
    shows=lambda colors, **_: METRICS[colors].source if colors in METRICS else None,
)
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
            description="layer, shape, or a metric such as price or demand. "
            "By default as before"
        ),
    ] = None,
) -> ViewRequest:
    """Draw areas such as countries or bidding zones on the map, and colour them.

    Lines and links follow the routes of a drawn layer that refers to them, in their own
    colours. Without this layer, they are straight.

    A metric of the results opens the overview of Analyze, because the map of Prepare
    colours by inputs only. At a chosen moment, the price is the one of that moment. If
    layers stand for different things, such as zones and countries, only the one with
    the most areas has the colours. While show_changes colours the network, a metric
    does not colour the areas.
    """
    known = shapes.layers(s.inputs)
    if not known:
        raise ActionError("This network has no shapes.")
    require_layers(known, layers)
    if colors in METRICS and METRICS[colors].source == "results" and s.results is None:
        raise ActionError("There are no results. Call optimize first.")
    return s.show("show_shapes", layers=layers, colors=colors)
