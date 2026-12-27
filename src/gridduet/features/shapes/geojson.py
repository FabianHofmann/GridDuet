"""Read areas and their properties from GeoJSON."""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import geopandas as gpd
import numpy as np
import shapely
from pyproj import CRS
from pyproj.exceptions import CRSError

from gridduet.core.grid import ActionError

DEGREES = "EPSG:4326"
CRS_NAME = re.compile(
    r"(?:urn:ogc:def:crs:)?EPSG:(?:[\w.]*:)?(\d+)|https?://.*/EPSG/[\w.]+/(\d+)",
    re.IGNORECASE,
)
"""Such as `EPSG:3035` or `urn:ogc:def:crs:EPSG::3035`."""


@dataclass(frozen=True)
class Features:
    geometry: gpd.GeoSeries
    properties: dict[str, list[str]]
    """The text of each feature, or an empty one. Without lists and the like."""
    skipped: int
    """Features without a geometry that can be read."""


def read(text: str) -> Features:
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise ActionError(f"This is no GeoJSON: {error}") from error
    kind = data.get("type") if isinstance(data, dict) else None
    if kind == "Topology":
        raise ActionError("This is TopoJSON. Convert it to GeoJSON first.")
    if kind == "FeatureCollection":
        features = data.get("features")
    elif kind == "Feature":
        features = [data]
    elif isinstance(data, dict) and ("coordinates" in data or "geometries" in data):
        features = [{"geometry": data}]
    else:
        raise ActionError("This is no GeoJSON: it has no features.")
    if not isinstance(features, list):
        raise ActionError("This is no GeoJSON: `features` is not a list.")
    features = [each for each in features if isinstance(each, dict)]
    found: Any = shapely.from_geojson(
        [json.dumps(each.get("geometry")) for each in features], on_invalid="ignore"
    )
    found = np.asarray(found, dtype=object)
    is_known = ~(shapely.is_missing(found) | shapely.is_empty(found))
    points, owners = shapely.get_coordinates(found, return_index=True)
    is_known[owners[~np.isfinite(points).all(axis=1)]] = False
    if not is_known.any():
        raise ActionError("The file has no areas that can be read.")
    kept = [each for each, known in zip(features, is_known, strict=True) if known]
    geometry = gpd.GeoSeries(shapely.force_2d(found[is_known]), crs=crs_of(data))
    west, south, east, north = geometry.total_bounds
    in_degrees = west >= -360 and east <= 360 and south >= -90.01 and north <= 90.01
    if geometry.crs.equals(DEGREES) and not in_degrees:
        raise ActionError(
            "The coordinates are not in degrees, and the file does not say what they "
            "are. Export it with the coordinate system EPSG:4326."
        )
    return Features(geometry, properties_of(kept), len(features) - len(kept))


def crs_of(data: dict[str, Any]) -> str:
    """GeoJSON is in degrees, but older files can name another system."""
    try:
        name = str(data["crs"]["properties"]["name"])
    except (KeyError, TypeError):
        return DEGREES
    if name.upper().endswith("CRS84"):
        return DEGREES
    match = CRS_NAME.fullmatch(name.strip())
    code = f"EPSG:{match[1] or match[2]}" if match else ""
    try:
        CRS.from_user_input(code)
    except CRSError as error:
        raise ActionError(f"The coordinate system '{name}' is not known.") from error
    return code


def properties_of(features: Sequence[dict[str, Any]]) -> dict[str, list[str]]:
    rows = []
    for each in features:
        given = each.get("properties")
        row = dict(given) if isinstance(given, dict) else {}
        if "id" in each:
            row.setdefault("id", each["id"])
        rows.append({str(key): as_text(value) for key, value in row.items()})
    names = dict.fromkeys(name for row in rows for name in row)
    found = {name: [row.get(name, "") for row in rows] for name in names}
    return {name: texts for name, texts in found.items() if any(texts)}


def as_text(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip() if isinstance(value, str | int | float) else ""
