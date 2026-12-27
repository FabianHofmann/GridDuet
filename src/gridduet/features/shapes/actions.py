"""Add areas to the network, such as countries or bidding zones, and delete them."""

import re
from itertools import compress
from typing import Annotated, Any, TypedDict

import numpy as np
import pandas as pd
import pypsa
import shapely
from pydantic import Field
from pypsa.components.groups import _check_name

from gridduet.core import grid, groups, overrides, shapes
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.grid import ActionError, Json
from gridduet.core.registry import action
from gridduet.core.session import Session
from gridduet.features.shapes import around, geojson
from gridduet.features.shapes.geojson import Features

SUFFIXES = (".geojson", ".json")
EXAMPLES = 3

FilePath = Annotated[
    str | None,
    Field(description="A .geojson or .json file in the workspace folder"),
]
Text = Annotated[str | None, Field(description="The GeoJSON, instead of a file")]


class Matches(TypedDict):
    refers_to: str
    count: int
    """How many shapes have a name that exists there."""


class Property(TypedDict):
    name: str
    examples: list[str]
    distinct: int
    matches: list[Matches]
    """What its values are names of, the best first."""


class Suggestion(TypedDict):
    name_property: str | None
    refers_to: str
    """Empty if the names match nothing in the network."""


class ShapeFile(TypedDict):
    total: int
    skipped: int
    """Features without a geometry that can be read."""
    properties: list[Property]
    references: list[str]
    """What shapes can stand for by name: Bus, or a column or group of the buses. For
    lines also Line, Link and other types that connect buses."""
    buses: int
    buses_inside: int
    """How many buses lie in one of the shapes."""
    suggested: Suggestion


class ImportedShapes(TypedDict):
    layer: str
    imported: int
    skipped: int
    refers_to: str | None
    matched: int
    """How many of the shapes stand for something in the network."""
    buses_placed: int
    buses_outside: int
    """Only with `place_buses`: they lie in no shape, and keep what they had."""


def read_file(s: Session, path: str | None, text: str | None) -> Features:
    if (path is None) == (text is None):
        raise ActionError("Give either `path` or `geojson`.")
    if path is not None:
        suffix = next((each for each in SUFFIXES if path.endswith(each)), SUFFIXES[0])
        file = s.file(path, suffix)
        if not file.is_file():
            raise ActionError(f"The file '{path}' does not exist.{files_in(s)}")
        text = file.read_text(encoding="utf-8-sig", errors="replace")
    return geojson.read(text or "")


def files_in(s: Session) -> str:
    found = sorted(
        str(p.relative_to(s.workspace)) for p in s.workspace.rglob("*.geojson")
    )
    return f" There are: {', '.join(found[:20])}." if found else ""


def matches_of(texts: list[str], known: dict[str, set[str]]) -> list[Matches]:
    found: list[Matches] = [
        {"refers_to": key, "count": count}
        for key, names in known.items()
        if (count := sum(text in names for text in texts))
    ]
    return sorted(found, key=lambda each: -each["count"])


def names_in(n: pypsa.Network) -> dict[str, set[str]]:
    """The names that a shape can have, for each thing it can stand for."""
    regions = shapes.regions_of(n)
    return {
        "Bus": set(grid.names(n, "Bus")),
        **{key: set(labels) for key, labels in regions.items()},
    }


def routes_in(n: pypsa.Network) -> dict[str, set[str]]:
    """The same for what a line can be the route of."""
    return {
        type_: names
        for type_, info in CATALOGUE.items()
        if "bus0" in info.main_attributes and (names := set(grid.names(n, type_)))
    }


def are_lines(features: Features) -> Any:
    return shapely.get_dimensions(features.geometry.to_numpy()) == 1


def guess(n: pypsa.Network, features: Features) -> Suggestion:
    """What fits best if nothing is given.

    Lines are routes if they can be, also with points such as substations beside them.
    Their files often have the buses at both ends, which are not what they stand for.
    """
    dimensions = shapely.get_dimensions(features.geometry.to_numpy())
    if not (dimensions == 1).any() or (dimensions == 2).any():
        return suggest(features, names_in(n))
    is_line = dimensions == 1
    others = {
        name: texts
        for name, texts in features.properties.items()
        if not re.fullmatch(r"bus_?\d*", name.lower())
    }
    lines = {name: list(compress(texts, is_line)) for name, texts in others.items()}
    routes = routes_in(n)
    # PyPSA exports have the names in one of these, so numbers there are no chance.
    exact = {
        name: texts
        for name, texts in lines.items()
        if name.lower() in {"name", *(type_.lower() for type_ in routes)}
    }
    for properties, numbers in ((lines, False), (exact, True)):
        own = Features(features.geometry[is_line], properties, 0)
        found = suggest(own, routes, numbers=numbers)
        if found["refers_to"]:
            return found
    return suggest(Features(features.geometry, others, 0), names_in(n))


def suggest(
    features: Features,
    known: dict[str, set[str]],
    least: float = shapes.FOUND,
    numbers: bool = False,
) -> Suggestion:
    """The property whose values are names in the network, and what they name.

    A file can have all countries of the world for a network with two. So it also counts
    how much of the network is found. Numbers alone say little, because the ids of many
    files and the names of many buses just count.
    """
    best: tuple[float, str, str] | None = None
    for name, texts in features.properties.items():
        for key, names in known.items():
            found = names.intersection(texts)
            is_number = all(name.isdecimal() for name in found)
            if not found or (least and is_number and not numbers):
                continue
            of_shapes = sum(text in names for text in texts) / len(texts)
            score = max(of_shapes, len(found) / len(names))
            if score >= least and (best is None or score > best[0]):
                best = score, name, key
    if best is not None:
        return {"name_property": best[1], "refers_to": best[2]}
    return {"name_property": naming(features), "refers_to": ""}


def naming(features: Features) -> str | None:
    """The property that most likely names the shapes."""

    def rank(name: str) -> tuple[int, bool]:
        return len(set(features.properties[name])), "name" in name.lower()

    return max(features.properties, key=rank, default=None)


def places(n: pypsa.Network, areas: Any) -> dict[str, int]:
    """The number of the area that each bus lies in, the smallest if there are more."""
    buses = groups.first_scenario(n, grid.components(n, "Bus").static)[["x", "y"]]
    buses = buses[shapes.has_place(buses)]
    if buses.empty:
        return {}
    areas = shapely.make_valid(areas)
    points = shapely.points(buses.x.astype(float), buses.y.astype(float))
    inside, area = shapely.STRtree(areas).query(points, predicate="intersects")
    is_area = shapely.get_dimensions(areas[area]) == 2
    found = pd.DataFrame({"bus": inside[is_area], "area": area[is_area]})
    found["size"] = shapely.area(areas[found.area])
    first = found.sort_values("size", kind="stable").drop_duplicates("bus")
    return {
        str(buses.index[bus]): int(number)
        for bus, number in zip(first.bus, first.area, strict=True)
    }


@action()
def read_geojson(s: Session, path: FilePath = None, geojson: Text = None) -> ShapeFile:
    """Look into a GeoJSON file before import_shapes: its properties, and what in the
    network their values are names of.
    """
    n = s.inputs
    features = read_file(s, path, geojson)
    known = names_in(n)
    is_line = are_lines(features)
    routes = routes_in(n) if is_line.any() else {}
    return {
        "total": len(features.geometry),
        "skipped": features.skipped,
        "properties": [
            {
                "name": name,
                "examples": list(dict.fromkeys(filter(None, texts)))[:EXAMPLES],
                "distinct": len(set(filter(None, texts))),
                # Buses and links often have the same names, but no area is a route.
                "matches": sorted(
                    [
                        *matches_of(list(compress(texts, is_line)), routes),
                        *matches_of(texts, known),
                    ],
                    key=lambda each: -each["count"],
                ),
            }
            for name, texts in features.properties.items()
        ],
        "references": [*routes, *known],
        "buses": len(grid.names(n, "Bus")),
        "buses_inside": len(places(n, features.geometry.to_crs(n.crs).to_numpy())),
        "suggested": guess(n, features),
    }


def confirm_replace(s: Session, layer: str, **_: Any) -> str | None:
    """As for deleting, but the human sees in the dialog that a layer is replaced."""
    names = [each.name for each in shapes.layers(s.inputs)]
    if s.actor == "human" or layer.strip() not in names:
        return None
    return f"Replace the layer '{layer.strip()}' with other shapes."


def changes_no_input(
    s: Session, refers_to: str | None = None, place_buses: bool = False, **_: Any
) -> bool:
    """A custom constraint can use a column that is there already."""
    is_known = refers_to in grid.components(s.network, "Bus").static or (
        refers_to in groups.custom(s.network)
    )
    return not (place_buses and is_known and overrides.patches(s.network))


@action(
    summary=lambda s, layer, place_buses=False, refers_to=None, **_: (
        f"Import the shapes '{layer}'"
        + (f" and set `{refers_to}` of the buses inside" if place_buses else "")
    ),
    edits_network=True,
    confirm=confirm_replace,
    keeps_results=changes_no_input,
)
def import_shapes(
    s: Session,
    layer: Annotated[
        str,
        Field(
            description="Name of the layer, such as `bidding zone`. One that exists "
            "is replaced"
        ),
    ],
    path: FilePath = None,
    geojson: Text = None,
    name_property: Annotated[
        str | None,
        Field(
            description="The property with the name of each shape, by default the one "
            "that fits best, see read_geojson"
        ),
    ] = None,
    refers_to: Annotated[
        str | None,
        Field(
            description="What these names are names of: `Bus` or another component "
            "type such as `Line`, or a column or group of the buses such as `country`. "
            "An empty text: nothing. By default what fits best"
        ),
    ] = None,
    place_buses: Annotated[
        bool,
        Field(
            description="Write the name of the shape that each bus lies in into the "
            "column `refers_to` of the buses, which can be a new one. For shapes whose "
            "names the network does not have yet"
        ),
    ] = False,
) -> ImportedShapes:
    """Add areas to the network from GeoJSON, such as countries or bidding zones.

    show_shapes then draws and colours them. Each stands for a bus, or for all buses
    with its name in a column. A line can also be the route of a Line or Link, which the
    map then draws along it. The results stay up to date, unless `place_buses`
    changes a column that a custom constraint could use. Without a preview, the human
    must confirm that a layer is replaced.
    """
    n = s.network
    layer = layer.strip()
    if not layer:
        raise ActionError("The layer needs a name.")
    features = read_file(s, path, geojson)
    texts = features.properties
    if name_property is not None and name_property not in texts:
        there = ", ".join(texts) or "none"
        raise ActionError(f"No shape has a property '{name_property}', only: {there}.")
    known = names_in(n)
    chosen = Features(
        features.geometry,
        texts if name_property is None else {name_property: texts[name_property]},
        features.skipped,
    )
    if place_buses:
        check_column(n, refers_to)
        name_property = name_property or naming(features)
    else:
        if refers_to:
            check_reference(refers_to, known)
            if refers_to in CATALOGUE:
                known = {refers_to: set(grid.names(n, refers_to))}
            else:
                known = {refers_to: known[refers_to]}
        fits = suggest(chosen, known, 0) if refers_to else guess(n, chosen)
        name_property = fits["name_property"]
        if refers_to is None:
            refers_to = fits["refers_to"]
    if name_property is None and refers_to:
        raise ActionError("The shapes have no properties, so they have no names.")
    count = len(features.geometry)
    names = texts[name_property] if name_property else [""] * count
    areas = features.geometry.to_crs(n.crs).to_numpy()
    if not np.isfinite(shapely.get_coordinates(areas)).all():
        raise ActionError("Some coordinates do not exist in the system of the network.")

    placed: dict[str, str] = {}
    if place_buses:
        assert refers_to
        placed = {bus: names[i] for bus, i in places(n, areas).items() if names[i]}
        if not placed:
            raise ActionError("No bus lies in one of these shapes.")
        groups.place_buses(n, refers_to, placed)

    replace_layer(n, layer, names, areas, refers_to)
    matched = 0
    if refers_to:
        found = (
            set(grid.names(n, refers_to))
            if refers_to in CATALOGUE
            else set(shapes.regions_of(n).get(refers_to, []))
        )
        matched = sum(name in found for name in names)
    return {
        "layer": layer,
        "imported": count,
        "skipped": features.skipped,
        "refers_to": refers_to or None,
        "matched": matched,
        "buses_placed": len(placed),
        "buses_outside": len(grid.names(n, "Bus")) - len(placed) if place_buses else 0,
    }


def replace_layer(
    n: pypsa.Network, layer: str, names: list[str], areas: Any, refers_to: str | None
) -> None:
    remove_layer(n, layer)
    n.add(
        "Shape",
        unique_names(names, layer, set(grid_names(n))),
        geometry=areas,
        component=refers_to or "",
        # A name that stands for nothing would be looked up in the network.
        idx=names if refers_to else "",
        type=layer,
    )


class CreatedAreas(TypedDict):
    layer: str
    created: int
    refers_to: str
    energy_carrier: str | None
    """Of the buses that have an area."""
    without: list[str]
    """Buses or labels that got none, at most 20: they have no coordinates, share a
    place with another one, or have no part of the border."""
    total_without: int


def usual_carrier(places: pd.DataFrame, carriers: pd.Series) -> str | None:
    """The energy carrier whose buses are at the most places."""
    found = around.one_for_each_place(places).index
    if found.empty:
        return None
    counts = {
        str(carrier): len(around.one_for_each_place(places.loc[buses.index]))
        for carrier, buses in carriers.groupby(carriers, sort=False)
    }
    return max(counts, key=lambda carrier: counts[carrier], default=None)


def borders_of(
    n: pypsa.Network, name: str, regions: dict[str, pd.Series]
) -> tuple[dict[Any, Any], dict[str, Any], bool]:
    """The areas of a layer, which of them a bus belongs to by its name or label, and
    whether they stand for nothing. A bus with None belongs to one without a shape.
    """
    layers = {layer.name: layer for layer in shapes.layers(n)}
    if name not in layers:
        there = ", ".join(layers) or "none"
        raise ActionError(f"There is no layer '{name}' of shapes, only: {there}.")
    layer = layers[name]
    known = layer.rows[layer.rows.geometry.notna()]
    valid = around.only_areas(shapely.make_valid(known.geometry.to_numpy()))
    members = shapes.stands_for(n, layer, regions)
    pieces: dict[Any, list[Any]] = {}
    for row, idx, area in zip(known.index, known.idx, valid, strict=True):
        if area is not None:
            # A country can have several shapes, which are divided together.
            key = ("name", idx) if idx in members else ("shape", row)
            pieces.setdefault(key, []).append(area)
    if not pieces:
        raise ActionError(f"The layer '{name}' has no areas.")
    borders = {key: around.joined(areas) for key, areas in pieces.items()}
    homes: dict[str, Any] = {}
    if layer.refers_to in regions:
        # A bus in a country without a shape gets nothing of another country.
        for bus, label in regions[layer.refers_to].items():
            key = ("name", label)
            homes[str(bus)] = key if key in borders else None
    else:
        for idx, behind in members.items():
            if ("name", idx) in borders:
                homes |= {bus: ("name", idx) for t, bus in behind if t == "Bus"}
    return borders, homes, layer.refers_to is None


@action(
    summary=lambda s, layer, refers_to="Bus", within=None, **_: (
        f"Create the areas '{layer}' around "
        + ("the buses" if refers_to == "Bus" else f"the buses of each {refers_to}")
        + (f", within '{within}'" if within else "")
    ),
    edits_network=True,
    confirm=lambda s, layer, **_: confirm_replace(s, layer),
    keeps_results=lambda s, **_: True,
)
def create_areas(
    s: Session,
    layer: Annotated[
        str, Field(description="Name of the new layer. One that exists is replaced")
    ],
    refers_to: Annotated[
        str,
        Field(
            description="What gets an area: `Bus` for each bus, or a column or group "
            "of the buses such as `country`, for one area around all buses of a label"
        ),
    ] = "Bus",
    energy_carrier: Annotated[
        str | None,
        Field(
            description="Only the buses with this carrier, such as AC. Buses of "
            "several carriers often share a place, which only one can have. By "
            "default the one with the most places, or all for a column. Buses inside "
            "composites never have an area"
        ),
    ] = None,
    within: Annotated[
        str | None,
        Field(
            description="A layer of get_shapes as the border, such as countries or "
            "offshore regions. Each of its shapes is divided between its own buses, by "
            "their name or label or else those inside. If the layer stands for "
            "nothing, one without buses is divided between the nearest. "
            "By default the areas end a little beyond the outer buses"
        ),
    ] = None,
) -> CreatedAreas:
    """Create areas around the buses, without a file: each point belongs to the nearest
    bus.

    show_shapes then draws and colours them. For areas of another form, write GeoJSON
    yourself and use import_shapes. Without a preview, the human must confirm that a
    layer is replaced.
    """
    n = s.network
    layer = layer.strip()
    if not layer:
        raise ActionError("The layer needs a name.")
    regions = shapes.regions_of(n)
    if refers_to != "Bus" and refers_to not in regions:
        there = ", ".join(["Bus", *regions])
        raise ActionError(f"The buses have no column '{refers_to}', only: {there}.")
    buses = shapes.outer_buses(n)
    carriers = buses.carrier.astype(object).fillna("")
    if energy_carrier is None and refers_to == "Bus":
        energy_carrier = usual_carrier(buses[["x", "y"]], carriers)
    if energy_carrier is not None:
        buses = buses[carriers == energy_carrier]
        if buses.empty:
            there = ", ".join(filter(None, carriers.unique()))
            raise ActionError(
                f"No bus outside of composites has the carrier '{energy_carrier}', "
                f"only: {there}."
            )
    labels = buses.index.to_series()
    if refers_to != "Bus":
        labels = regions[refers_to].reindex(buses.index)
        labels = labels[labels.notna() & (labels != "")]
        buses = buses.loc[labels.index]
    borders, homes, fill = (
        borders_of(n, within, regions) if within else (None, {}, False)
    )
    # Before one bus is chosen for each place, so that it is one that can have an area.
    lost = [bus for bus, home in homes.items() if home is None]
    places = around.one_for_each_place(buses.loc[~buses.index.isin(lost), ["x", "y"]])
    found = around.divide(places, borders, homes, bool(n.crs.is_geographic), fill)
    if not found:
        raise ActionError("None of the buses has coordinates in this area.")
    pieces: dict[str, list[Any]] = {}
    for bus, area in found.items():
        pieces.setdefault(str(labels[bus]), []).append(area)
    areas = [around.joined(own) for own in pieces.values()]
    replace_layer(n, layer, list(pieces), areas, refers_to)
    without = [str(name) for name in labels.unique() if str(name) not in pieces]
    return {
        "layer": layer,
        "created": len(pieces),
        "refers_to": refers_to,
        "energy_carrier": energy_carrier,
        "without": without[:20],
        "total_without": len(without),
    }


def grid_names(n: pypsa.Network) -> list[str]:
    return [str(name) for name in groups.first_scenario(n, n.c.shapes.static).index]


def unique_names(names: list[str], layer: str, taken: set[str]) -> list[str]:
    """`DE onshore`, because a country can have a shape in several layers."""
    found = []
    numbers: dict[str, int] = {}
    for name in names:
        start = unique = f"{name} {layer}".strip()
        number = numbers.get(start, 1)
        while unique in taken:
            number += 1
            unique = f"{start} {number}"
        numbers[start] = number
        taken.add(unique)
        found.append(unique)
    return found


def check_reference(refers_to: str, known: dict[str, set[str]]) -> None:
    if refers_to not in known and refers_to not in CATALOGUE:
        there = ", ".join(known)
        raise ActionError(
            f"The buses have no column or group '{refers_to}', only: {there}. "
            "`place_buses` can add it."
        )


def check_column(n: pypsa.Network, column: str | None) -> None:
    """Refuse to write labels into a column with another meaning."""
    if not column:
        raise ActionError("Give the column for the buses in `refers_to`.")
    if column in groups.custom(n):
        if groups.keys(n, column):
            raise ActionError(f"The group '{column}' has several keys.")
        return
    try:
        _check_name(column, groups.custom(n))
    except ValueError as error:
        raise ActionError(str(error)) from error
    c = grid.components(n, "Bus")
    if column in c.defaults.index or column in groups.BUILT_IN:
        raise ActionError(f"The column '{column}' of the buses has another meaning.")
    if column in c.static and column not in groups.text_columns(n, "Bus"):
        raise ActionError(f"The column '{column}' of the buses has no names.")


def remove_layer(n: pypsa.Network, name: str) -> int:
    """Remove the shapes of a layer, if there is one."""
    layers = shapes.layers(n)
    found = next((layer for layer in layers if layer.name == name), None)
    if found is None:
        if any((layer.rows["type"] == name).any() for layer in layers):
            there = ", ".join(layer.name for layer in layers)
            raise ActionError(f"There are several layers '{name}': {there}.")
        return 0
    n.remove("Shape", list(found.rows.index))
    return len(found.rows)


def confirm_delete(s: Session, layer: str) -> str:
    found: Any = {each.name: each for each in shapes.layers(s.inputs)}
    if layer not in found:
        there = ", ".join(found) or "none"
        raise ActionError(f"There is no layer '{layer}' of shapes, only: {there}.")
    return f"Delete the layer '{layer}' with {len(found[layer].rows)} shapes."


@action(
    summary=lambda s, layer: f"Delete the shapes '{layer}'",
    edits_network=True,
    confirm=confirm_delete,
    keeps_results=lambda s, **_: True,
)
def delete_shapes(s: Session, layer: str) -> Json:
    """Delete a layer of shapes, see get_shapes. The buses keep their columns.

    The human must confirm this in the GUI.
    """
    # In a proposal, nothing has asked for the reason to confirm.
    confirm_delete(s, layer)
    return {"deleted": remove_layer(s.network, layer)}
