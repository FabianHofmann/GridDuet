"""Divide the land between the buses, so that each point belongs to the nearest one."""

from collections.abc import Hashable, Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd
import shapely

from gridduet.core.shapes import has_place

DIGITS = 6
"""Buses that are closer than this share a place."""
MARGIN = 0.1
"""How far areas without a border reach beyond the buses, as a share of the whole."""
ALONE = 0.25
"""The same around a single bus, in degrees."""
SHIFT = 1e-8
"""As a share of the whole. Places in a regular grid give wrong cells without it."""


def one_for_each_place(places: pd.DataFrame) -> pd.DataFrame:
    """The first bus at each place, without those that have no coordinates."""
    return places[has_place(places)].astype(float).round(DIGITS).drop_duplicates()


def divide(
    places: pd.DataFrame,
    borders: Mapping[Hashable, Any] | None,
    homes: Mapping[str, Hashable],
    is_in_degrees: bool,
    fill: bool = False,
) -> dict[str, Any]:
    """An area for each bus, by its name.

    Each border is divided between its own buses, so that no area crosses one. `homes`
    has the border of a bus. A bus that is not there belongs to the border around it, or
    else to the nearest one if that belongs to nobody by name. With `fill`, borders
    without any bus are divided between all that are not in `homes`, which can then have
    a part of several.
    """
    if places.empty:
        return {}
    # A degree of longitude is shorter in the north.
    scale = np.cos(np.radians(places.y.mean())) if is_in_degrees else 1.0
    points = shapely.points(places.x * scale, places.y)
    if borders is None:
        around = shapely.convex_hull(shapely.multipoints(points))
        west, south, east, north = shapely.bounds(around)
        size = float(np.hypot(east - west, north - south))
        margin = MARGIN * size or (ALONE if is_in_degrees else ALONE * 111_000)
        cells = divided(shapely.buffer(around, margin), points)
        return named(places.index, stretched(cells, 1 / scale))
    keys = list(borders)
    areas = stretched(np.array([borders[key] for key in keys], dtype=object), scale)
    nearest = shapely.STRtree(areas).nearest(points)
    is_inside = shapely.intersects(areas[nearest], points)
    own: dict[Hashable, list[int]] = {}
    outside: list[int] = []
    named_ones = set(homes.values())
    for i, (bus, near) in enumerate(zip(places.index, nearest, strict=True)):
        if bus not in homes and not is_inside[i]:
            outside.append(i)
        else:
            own.setdefault(homes.get(bus, keys[near]), []).append(i)
    for i in outside:
        near = keys[nearest[i]]
        if near in own and near not in named_ones:
            own[near].append(i)
    divisions = [(areas[keys.index(key)], rows) for key, rows in own.items()]
    empty = [area for key, area in zip(keys, areas, strict=True) if key not in own]
    others = [i for i, bus in enumerate(places.index) if bus not in homes]
    if fill and empty and others:
        divisions.append((shapely.union_all(empty), others))
    pieces: dict[str, list[Any]] = {}
    for area, rows in divisions:
        cells = stretched(divided(area, points[rows]), 1 / scale)
        for bus, piece in named(places.index[rows], cells).items():
            pieces.setdefault(bus, []).append(piece)
    return {bus: joined(own) for bus, own in pieces.items()}


def divided(area: Any, points: Any) -> Any:
    """The part of an area that is nearest to each point."""
    if len(points) == 1:
        return np.array([area], dtype=object)
    everything = shapely.total_bounds([area, *points])
    size = max(everything[2:] - everything[:2])
    shift = np.random.default_rng(0).uniform(-size, size, (len(points), 2)) * SHIFT
    cells = shapely.voronoi_polygons(
        shapely.multipoints(shapely.get_coordinates(points) + shift),
        extend_to=shapely.box(*everything),
        ordered=True,
    )
    shapely.prepare(area)
    return only_areas(shapely.intersection(shapely.get_parts(cells), area))


def only_areas(shapes: Any) -> Any:
    """Without the lines and points where two shapes only touch. None if nothing is
    left."""
    found = np.empty(len(shapes), dtype=object)
    for i, shape in enumerate(shapes):
        parts = shapely.get_parts(shape)
        while (shapely.get_type_id(parts) == 7).any():
            parts = shapely.get_parts(parts)
        parts = parts[(shapely.get_dimensions(parts) == 2) & (shapely.area(parts) > 0)]
        if len(parts):
            found[i] = parts[0] if len(parts) == 1 else shapely.union_all(parts)
    return found


def stretched(shapes: Any, factor: float) -> Any:
    return shapely.transform(shapes, lambda points: points * [factor, 1.0])


def named(names: Sequence[str] | pd.Index, shapes: Any) -> dict[str, Any]:
    pairs = zip(names, shapes, strict=True)
    return {str(name): shape for name, shape in pairs if shape is not None}


def joined(areas: Sequence[Any]) -> Any:
    """One area of several neighbours, without gaps where they meet."""
    if len(areas) == 1:
        return areas[0]
    west, south, east, north = shapely.total_bounds(areas)
    grid = max(east - west, north - south) * 1e-9
    return only_areas([shapely.union_all(areas, grid_size=grid)])[0]
