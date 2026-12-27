import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import pypsa
import pytest
import shapely

from gridduet.core import parts
from gridduet.core.grid import ActionError
from gridduet.features.results.shapes.outlines import outlines


def one(found: Any, layer: str) -> Any:
    return next(each for each in found["layers"] if each["name"] == layer)


def by_label(found: Any, layer: str) -> dict[str, Any]:
    return {shape["label"]: shape for shape in one(found, layer)["shapes"]}


def add(n: pypsa.Network, idx: list[str], **columns: Any) -> None:
    """Squares side by side."""
    start = len(n.c.shapes.static)
    names = [f"s{start + i}" for i in range(len(idx))]
    boxes = [shapely.box(i, 0, i + 1, 1) for i in range(len(idx))]
    n.add("Shape", names, geometry=boxes, idx=idx, **columns)


@pytest.fixture
def countries(session: Any) -> pypsa.Network:
    n = session.network
    north = ["Hamburg", "Berlin", "Hannover"]
    n.buses["country"] = ["N" if bus in north else "S" for bus in n.buses.index]
    return n


def test_the_example_has_a_zone_for_each_bus(call: Any) -> None:
    found = call("get_shapes", colors="demand", with_geometry=True)
    assert one(found, "zone")["refers_to"] == "Bus"
    zones = by_label(found, "zone")
    assert zones["Munich"]["components"] == [{"type": "Bus", "name": "Munich"}]
    assert zones["Munich"]["value"] == pytest.approx(34200, rel=1e-3)
    assert found["unit"] == "MWh"
    munich = shapely.from_geojson(json.dumps(zones["Munich"]["geometry"]))
    assert munich.contains(shapely.Point(11.58, 48.14))
    # Without the long parts, the agent still learns what there is.
    short = by_label(call("get_shapes", limit=2), "zone")
    assert len(short) == 2
    assert short["Hamburg"]["geometry"] is None and short["Hamburg"]["count"] == 1


@pytest.mark.parametrize(
    ("columns", "layer"),
    [
        ({"component": "country", "type": "land"}, "land"),
        # As in PyPSA-Eur.
        ({"type": "country"}, "country"),
        ({"type": "offshore"}, "offshore"),
        ({}, "shapes"),
    ],
)
def test_shapes_can_stand_for_a_column(
    call: Any, countries: Any, columns: Any, layer: str
) -> None:
    add(countries, ["N", "S", "X"], **columns)
    found = call("get_shapes", colors="demand", with_geometry=True)
    assert one(found, layer)["refers_to"] == "country"
    shapes = by_label(found, layer)
    # Munich, Cologne, Frankfurt, and the bus inside the storage.
    assert shapes["S"]["count"] == 4
    assert shapes["S"]["value"] == pytest.approx(34200 + 39600 + 32400, rel=1e-3)
    analysis = call("get_analysis", metric="demand", group_by="country")
    totals = {group["key"]: group["total"] for group in analysis["groups"]}
    assert shapes["N"]["value"] == pytest.approx(totals["N"])
    assert shapes["X"]["count"] == 0 and shapes["X"]["value"] is None
    assert shapes["S"]["group"] is None
    call("edit_group", name="country")
    grouped = by_label(call("get_shapes", colors="demand"), layer)
    assert grouped["S"]["group"] == "country"
    assert grouped["S"]["value"] == shapes["S"]["value"]


def test_shapes_can_stand_for_nothing(call: Any, countries: Any) -> None:
    add(countries, ["a lake", "a wood"], type="nature")
    add(countries, ["N"], component="planet", type="other")
    found = call("get_shapes", colors="demand", with_geometry=True)
    for layer in ("nature", "other"):
        assert one(found, layer)["refers_to"] is None
        assert all(shape["value"] is None for shape in one(found, layer)["shapes"])


def test_layers_with_the_same_type_have_different_names(
    call: Any, countries: Any
) -> None:
    add(countries, ["N", "S"], component="country", type="zone")
    names = [layer["name"] for layer in call("get_shapes")["layers"]]
    assert names == ["zone (Bus)", "zone (country)"]


def test_shapes_follow_what_is_renamed(call: Any, countries: Any) -> None:
    call("edit_group", name="country")
    add(countries, ["N", "S"], type="country")
    rename = {"type": "Bus", "name": "Munich", "values": {}, "new_name": "München"}
    call("update_components", components=[rename])
    call("edit_group", name="country", rename={"N": "North"})
    found = call("get_shapes")
    assert by_label(found, "zone")["München"]["count"] == 1
    assert by_label(found, "country")["North"]["count"] == 3
    call("undo")
    call("undo")
    found = call("get_shapes")
    assert by_label(found, "zone")["Munich"]["count"] == 1
    assert by_label(found, "country")["N"]["count"] == 3


def test_results_can_colour_shapes(call: Any) -> None:
    with pytest.raises(ActionError, match="no results"):
        call("show_shapes", colors="price")
    assert "price" not in [each["key"] for each in call("get_shapes")["choices"]]
    call("optimize")
    call.wait_for_run()
    found = call("get_shapes", colors="price")
    prices = call("get_analysis", metric="price", group_by="bus", limit=100)
    expected = {group["key"]: group["total"] for group in prices["groups"]}
    for label, shape in by_label(found, "zone").items():
        assert shape["value"] == expected[label]
    assert "price" in [each["key"] for each in found["choices"]]
    call("show_shapes", colors="price")


def test_show_shapes_checks_what_it_shows(call: Any, session: Any) -> None:
    call("show_shapes", layers=["zone"], colors="shape")
    call("show_shapes", layers=[])
    for wrong in ({"layers": ["moon"]}, {"colors": "taste"}):
        with pytest.raises(ActionError):
            call("show_shapes", **wrong)
    call("new_network")
    assert call("get_shapes")["layers"] == []
    with pytest.raises(ActionError, match="no shapes"):
        call("show_shapes")


def test_shapes_work_with_scenarios_and_after_saving(call: Any, session: Any) -> None:
    before = by_label(call("get_shapes", colors="demand"), "zone")
    call("save_network", path="zones.nc")
    saved = parts.load(Path(session.workspace) / "zones.nc")
    assert len(saved.shapes) == 6
    session.network.set_scenarios({"calm": 0.5, "windy": 0.5})
    session.mark_changed()
    assert by_label(call("get_shapes", colors="demand"), "zone") == before
    rename = {"type": "Bus", "name": "Munich", "values": {}, "new_name": "München"}
    call("update_components", components=[rename])
    assert by_label(call("get_shapes"), "zone")["München"]["count"] == 1


def test_outlines_are_in_degrees_and_neighbours_differ(
    call: Any, countries: Any
) -> None:
    zones = one(call("get_shapes", with_geometry=True), "zone")["shapes"]
    areas = [shapely.from_geojson(json.dumps(zone["geometry"])) for zone in zones]
    for i, zone in enumerate(zones):
        for j in range(i):
            if areas[i].intersects(areas[j]):
                assert zone["tint"] != zones[j]["tint"]
    metres = countries.shapes.geometry.to_crs("EPSG:3035")
    for found, area in zip(outlines(metres), areas, strict=True):
        there = shapely.from_geojson(json.dumps(found))
        assert there.symmetric_difference(area).area < 0.01 * area.area


def test_outlines_keep_what_is_empty_or_crosses_itself() -> None:
    bow = shapely.Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])
    line = shapely.LineString([(0, 0), (1, 1)])
    found = outlines(gpd.GeoSeries([bow, line, None], crs="EPSG:4326"))
    assert found[0] is not None and found[2] is None
    assert found[1] is not None and found[1]["type"] == "LineString"


def test_outlines_of_odd_geometries() -> None:
    square = shapely.box(0, 0, 1, 1)
    mixed = shapely.GeometryCollection([square, shapely.LineString([(1, 1), (2, 2)])])
    nested = shapely.GeometryCollection([mixed, shapely.Point(3, 3)])
    far = shapely.Point(float("inf"), 0)
    gap = shapely.Polygon([(0, 0), (float("nan"), 0), (1, 1), (0, 1)])
    found = outlines(gpd.GeoSeries([mixed, square, far, nested, gap], crs="EPSG:4326"))
    assert found[3] is not None and found[3]["type"] == "Polygon" and found[4] is None
    assert found[0] is not None and found[0]["type"] == "Polygon"
    assert found[1] is not None and found[2] is None


def test_a_column_with_a_label_for_each_bus_has_values(call: Any, session: Any) -> None:
    n = session.network
    n.buses["country"] = [f"C{i}" for i in range(len(n.buses))]
    add(n, ["C0", "C1"], type="country")
    values = by_label(call("get_shapes", colors="demand"), "country")
    zones = by_label(call("get_shapes", colors="demand"), "zone")
    first, second = n.buses.index[:2]
    assert values["C0"]["value"] == zones[first]["value"]
    assert values["C1"]["value"] == zones[second]["value"]


def test_what_is_not_counted_has_no_value(call: Any, session: Any) -> None:
    n = session.network
    n.add("Bus", "air", carrier="co2", unit="t_co2")
    n.add("Load", "air load", bus="air", p_set=7)
    add(n, ["air"], component="Bus", type="other")
    add(n, ["Hamburg-Berlin"], component="Line", type="corridor")
    found = call("get_shapes", colors="demand")
    assert by_label(found, "other")["air"]["value"] is None
    found = call("get_shapes", colors="installed_capacity")
    assert by_label(found, "corridor")["Hamburg-Berlin"]["value"] is None


def test_no_value_for_a_bus_that_the_run_did_not_know(call: Any) -> None:
    call("optimize")
    call.wait_for_run()
    rename = {"type": "Bus", "name": "Munich", "values": {}, "new_name": "Muc"}
    call("update_components", components=[rename])
    assert by_label(call("get_shapes", colors="supply"), "zone")["Muc"]["value"] is None


def test_the_price_at_a_moment(call: Any, session: Any, countries: Any) -> None:
    add(countries, ["N", "S"], type="country")
    call("optimize")
    call.wait_for_run()
    prices = session.results.c.buses.dynamic["marginal_price"].iloc[3]
    found = call("get_shapes", colors="price", snapshot=3)
    assert by_label(found, "zone")["Berlin"]["value"] == pytest.approx(prices["Berlin"])
    north = prices[["Hamburg", "Berlin", "Hannover"]].mean()
    assert by_label(found, "country")["N"]["value"] == pytest.approx(north)
    for wrong in ({"colors": "price", "snapshot": 24}, {"snapshot": 3}):
        with pytest.raises(ActionError):
            call("get_shapes", **wrong)


def test_a_country_and_its_sea_have_the_same_tint(call: Any, countries: Any) -> None:
    add(countries, ["N", "S"], component="country", type="land")
    add(countries, ["S", "N"], component="country", type="sea")
    found = call("get_shapes", with_geometry=True)
    land, sea = by_label(found, "land"), by_label(found, "sea")
    assert land["N"]["tint"] == sea["N"]["tint"] != land["S"]["tint"]


@pytest.mark.parametrize("metric", ["marginal_cost", "demand", "installed_capacity"])
def test_a_link_between_areas_counts_as_in_the_statistics(
    call: Any, countries: Any, metric: str
) -> None:
    n = countries
    n.buses.loc["Cologne", "country"] = "W"
    link = {"p_nom": 100, "marginal_cost": 7, "efficiency": 0.9}
    n.add("Link", "tie", bus0="Hannover", bus1="Cologne", carrier="tie", **link)
    add(n, ["N", "S", "W"], type="country")
    found = by_label(call("get_shapes", colors=metric), "country")
    expected = call("get_analysis", metric=metric, group_by="country")
    totals = {group["key"]: group["total"] for group in expected["groups"]}
    for label in "NSW":
        assert found[label]["value"] == pytest.approx(totals[label])
