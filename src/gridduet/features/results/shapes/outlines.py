"""Make shapes small enough to draw them, and find colours that tell them apart."""

import hashlib
import json
import math
from collections import OrderedDict
from collections.abc import Sequence
from typing import Any

import geopandas as gpd
import numpy as np
import shapely

from gridduet.core.grid import Json

DETAIL = 4000
"""Nothing smaller than this fraction of the whole is drawn. A country has a hundred
thousand points in some networks, and a screen has fewer pixels."""
KEPT = 8
COLLECTION = shapely.GeometryType.GEOMETRYCOLLECTION

_known: OrderedDict[str, list[Json | None]] = OrderedDict()


def outlines(shapes: gpd.GeoSeries) -> list[Json | None]:
    """Each shape as GeoJSON in degrees. Those that are not set are None."""
    # An edit of the network reads them again, but rarely changes them.
    digest = hashlib.sha256(str(shapes.crs).encode())
    for wkb in shapely.to_wkb(shapes.to_numpy()):
        digest.update(wkb or b"-")
    key = digest.hexdigest()
    if key not in _known:
        _known[key] = simplified(shapes)
        while len(_known) > KEPT:
            _known.popitem(last=False)
    _known.move_to_end(key)
    return _known[key]


def simplified(shapes: gpd.GeoSeries) -> list[Json | None]:
    if shapes.crs is not None and not shapes.crs.equals("EPSG:4326"):
        shapes = shapes.to_crs("EPSG:4326")
    found: Any = shapes.to_numpy().copy()
    # A place that a projection does not reach is infinitely far away.
    is_drawn = ~(shapely.is_missing(found) | shapely.is_empty(found))
    points, owners = shapely.get_coordinates(found, return_index=True)
    is_drawn[owners[~np.isfinite(points).all(axis=1)]] = False
    found[~is_drawn] = None
    if not is_drawn.any():
        return [None] * len(found)
    west, south, east, north = shapely.total_bounds(found[is_drawn])
    tolerance = max(east - west, north - south) / DETAIL
    is_area = is_drawn & (shapely.get_dimensions(found) == 2)
    # Repaired areas can come with loose lines and points.
    is_mixed = is_area & (shapely.get_type_id(found) == COLLECTION)
    for i in np.flatnonzero(is_mixed):
        parts = shapely.get_parts(shapely.make_valid(found[i]))
        # A collection can have others inside.
        while (shapely.get_type_id(parts) == COLLECTION).any():
            parts = shapely.get_parts(parts)
        found[i] = shapely.union_all(parts[shapely.get_dimensions(parts) == 2])
    found[is_area] = simplified_areas(found[is_area], tolerance)
    is_line = is_drawn & (shapely.get_dimensions(found) == 1)
    found[is_line] = shapely.simplify(found[is_line], tolerance)
    digits = 6 if tolerance <= 0 else max(1, 1 - math.floor(math.log10(tolerance)))
    found[is_drawn] = shapely.transform(
        found[is_drawn], lambda points: np.round(points, digits)
    )
    texts = shapely.to_geojson(found)
    return [
        json.loads(text) if drawn else None
        for text, drawn in zip(texts, is_drawn, strict=True)
    ]


def simplified_areas(areas: Any, tolerance: float) -> Any:
    """Neighbours keep the same border, so no gap opens between them."""
    # Here, the tolerance is the side of a square that may go, and not a distance.
    side = 2 * tolerance
    try:
        return shapely.coverage_simplify(areas, side)
    except shapely.GEOSException:
        pass  # Areas that cross themselves. The next line repairs them.
    try:
        return shapely.coverage_simplify(
            shapely.set_precision(areas, tolerance / 50), side
        )
    except shapely.GEOSException:
        return shapely.simplify(areas, tolerance)


def tints(outlines: Sequence[Json | None], labels: Sequence[str]) -> list[int]:
    """A number for each shape, with other numbers for its neighbours.

    Shapes with the same label, such as a country and its sea, have the same one.
    """
    found = shapely.from_geojson(
        [None if each is None else json.dumps(each) for each in outlines]
    )
    pairs = shapely.STRtree(found).query(found, predicate="intersects")
    beside: dict[str, set[str]] = {label: set() for label in labels}
    for one, other in pairs.T:
        if labels[one] != labels[other]:
            beside[labels[one]].add(labels[other])
    tint: dict[str, int] = {}
    # Those with the most neighbours have the least choice.
    for label in sorted(beside, key=lambda label: (-len(beside[label]), label)):
        taken = {tint.get(other) for other in beside[label]}
        tint[label] = next(i for i in range(len(taken) + 1) if i not in taken)
    return [tint[label] for label in labels]
