"""Divide the land between the buses, so that each point belongs to the nearest one."""

from collections.abc import Hashable, Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd
import shapely

DIGITS = 6
"""Buses that are closer than this share a place."""
MARGIN = 0.1
"""How far areas without a border reach beyond the buses, as a share of the whole."""
ALONE = 0.25
"""The same around a single bus, in degrees."""


def one_for_each_place(places: pd.DataFrame) -> pd.DataFrame:
    """The first bus at each place, without those that have no coordinates."""
    places = places.astype(float)
    # Zero is what a bus without coordinates has.
    is_set = np.isfinite(places).all(axis=1) & (places != 0).any(axis=1)
    return places[is_set].round(DIGITS).drop_duplicates()


def divide(
    places: pd.DataFrame,
    borders: Mapping[Hashable, Any] | None,
    homes: Mapping[str, Hashable | None],
    is_in_degrees: bool,
) -> dict[str, Any]:
    """An area for each bus, by its name.

    Each border is divided between its own buses, so that no area crosses one. `homes`
    has the border of a bus, or None if it can be in none. A bus that is not there
    belongs to the border around it, or else to the nearest one.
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
    own: dict[Hashable, list[int]] = {}
    for i, (bus, near) in enumerate(zip(places.index, nearest, strict=True)):
        home = homes[bus] if bus in homes else keys[near]
        if home is not None:
            own.setdefault(home, []).append(i)
    found: dict[str, Any] = {}
    for key, rows in own.items():
        cells = divided(areas[keys.index(key)], points[rows])
        found |= named(places.index[rows], stretched(cells, 1 / scale))
    return found


def divided(area: Any, points: Any) -> Any:
    """The part of an area that is nearest to each point."""
    if len(points) == 1:
        return np.array([area], dtype=object)
    everything = shapely.union_all([area, shapely.multipoints(points)])
    cells = shapely.voronoi_polygons(
        shapely.multipoints(points), extend_to=everything, ordered=True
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
    west, south, east, north = shapely.total_bounds(areas)
    grid = max(east - west, north - south) * 1e-9
    return only_areas([shapely.union_all(areas, grid_size=grid)])[0]
