import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import pypsa
import pytest
import shapely

from gridduet.core import parts
from gridduet.core.grid import ActionError

NORTH = shapely.box(5, 51.5, 16, 56)
SOUTH = shapely.box(5, 47, 16, 51.5)


def feature(geometry: Any, **properties: Any) -> dict[str, Any]:
    found = None if geometry is None else shapely.geometry.mapping(geometry)
    return {"type": "Feature", "geometry": found, "properties": properties}


def collection(*features: Any, **more: Any) -> str:
    return json.dumps({"type": "FeatureCollection", "features": features, **more})


HALVES = collection(
    feature(NORTH, code=1, name="North"), feature(SOUTH, code=2, name="South")
)


def layer(call: Any, name: str, **arguments: Any) -> Any:
    layers = call("get_shapes", **arguments)["layers"]
    found = next(each for each in layers if each["name"] == name)
    return found["refers_to"], {shape["label"]: shape for shape in found["shapes"]}


@pytest.fixture
def countries(session: Any) -> pypsa.Network:
    n = session.network
    north = ["Hamburg", "Berlin", "Hannover"]
    n.buses["country"] = ["N" if bus in north else "S" for bus in n.buses.index]
    return n


def test_shapes_find_the_buses_of_their_name(call: Any, session: Any) -> None:
    text = collection(
        feature(NORTH, id="a", town="Hamburg"),
        feature(SOUTH, id="b", town="Munich"),
        feature(None, id="c", town="Berlin"),
    )
    found = call("read_geojson", geojson=text)
    assert (found["total"], found["skipped"]) == (2, 1)
    assert found["suggested"] == {"name_property": "town", "refers_to": "Bus"}
    town = next(each for each in found["properties"] if each["name"] == "town")
    assert town["matches"] == [{"refers_to": "Bus", "count": 2}]
    result = call("import_shapes", layer="town", geojson=text)
    assert (result["imported"], result["matched"], result["skipped"]) == (2, 2, 1)
    refers_to, shapes = layer(call, "town", colors="demand")
    assert refers_to == "Bus"
    assert shapes["Munich"]["value"] == pytest.approx(34200, rel=1e-3)
    assert layer(call, "zone")[1].keys() >= {"Hamburg", "Munich"}
    call("undo")
    assert [each["name"] for each in call("get_shapes")["layers"]] == ["zone"]
    assert "Hamburg town" not in session.network.shapes.index


def test_a_file_of_the_world_fits_a_network_with_two_countries(
    call: Any, countries: Any
) -> None:
    others = [feature(shapely.box(i, 0, i + 1, 1), iso=f"X{i}") for i in range(30)]
    text = collection(*others, feature(NORTH, iso="N"), feature(SOUTH, iso="S"))
    result = call("import_shapes", layer="land", geojson=text)
    assert result["refers_to"] == "country" and result["matched"] == 2
    assert layer(call, "land")[1]["N"]["count"] == 3


def test_buses_get_the_name_of_the_shape_around_them(call: Any, session: Any) -> None:
    found = call("read_geojson", geojson=HALVES)
    assert found["suggested"] == {"name_property": "name", "refers_to": ""}
    assert found["buses_inside"] == found["buses"] == len(session.network.buses)
    arguments = {"layer": "half", "geojson": HALVES, "place_buses": True}
    result = call("import_shapes", **arguments, refers_to="region")
    assert result["matched"] == 2 and result["buses_outside"] == 0
    assert session.network.buses.region["Berlin"] == "North"
    assert session.network.buses.region["Munich"] == "South"
    analysis = call("get_analysis", metric="demand", group_by="region")
    totals = {group["key"]: group["total"] for group in analysis["groups"]}
    shapes = layer(call, "half", colors="demand")[1]
    assert shapes["North"]["value"] == pytest.approx(totals["North"])
    for column in (None, "", "Bus", "v_nom", "carrier", "Two words", "buses"):
        with pytest.raises(ActionError):
            call("import_shapes", **arguments, refers_to=column)
    far = collection(feature(shapely.box(100, 0, 101, 1), name="Far"))
    with pytest.raises(ActionError, match="No bus"):
        call(
            "import_shapes",
            layer="far",
            geojson=far,
            place_buses=True,
            refers_to="region",
        )


def test_buses_in_no_shape_keep_their_label(call: Any, countries: Any) -> None:
    call("edit_group", name="country")
    # The smaller one counts where two overlap.
    munich = shapely.Point(11.58, 48.14).buffer(0.5)
    text = collection(feature(SOUTH, name="Big"), feature(munich, name="Small"))
    result = call(
        "import_shapes",
        layer="land",
        geojson=text,
        refers_to="country",
        place_buses=True,
    )
    assert result["buses_outside"] >= 3
    labels = {
        each["name"]: each
        for each in call("get_groups", group="country")["groups"][0]["labels"]
    }
    assert labels.keys() == {"N", "S", "Big", "Small"}
    refers_to, shapes = layer(call, "land")
    assert refers_to == "country" and shapes["Small"]["count"] == 1
    assert layer(call, "land")[1]["Small"]["group"] == "country"


def test_a_layer_is_replaced_and_deleted(call: Any, session: Any) -> None:
    call("import_shapes", layer="zone", geojson=HALVES, refers_to="")
    refers_to, shapes = layer(call, "zone")
    assert refers_to is None and len(shapes) == 2
    assert all(shape["count"] == 0 for shape in shapes.values())
    waiting = call("delete_shapes", layer="zone")
    assert "2 shapes" in waiting["reason"]
    call.confirm(waiting)
    assert call("get_shapes")["layers"] == []
    call("undo")
    assert len(layer(call, "zone")[1]) == 2
    with pytest.raises(ActionError, match="no layer"):
        call("delete_shapes", layer="moon")


def test_shapes_of_the_same_name_are_all_kept(call: Any) -> None:
    islands = [feature(shapely.box(i, 0, i + 0.5, 1), name="Munich") for i in range(3)]
    call("import_shapes", layer="isle", geojson=collection(*islands))
    found = call("get_shapes", layers=["isle"])["layers"][0]["shapes"]
    names = [shape["name"] for shape in found]
    assert names == ["Munich isle", "Munich isle 2", "Munich isle 3"]


@pytest.mark.parametrize(
    "name",
    [
        "EPSG:3035",
        "urn:ogc:def:crs:EPSG::3035",
        "urn:ogc:def:crs:EPSG:9.8.6:3035",
        "http://www.opengis.net/def/crs/EPSG/0/3035",
    ],
)
def test_other_coordinates_are_converted(call: Any, session: Any, name: str) -> None:
    metres = gpd.GeoSeries([SOUTH], crs="EPSG:4326").to_crs("EPSG:3035")[0]
    text = [feature(metres, name="Munich")]
    crs = {"type": "name", "properties": {"name": name}}
    call("import_shapes", layer="new", geojson=collection(*text, crs=crs))
    area = session.network.shapes.geometry["Munich new"]
    assert area.symmetric_difference(SOUTH).area < 0.02 * SOUTH.area
    with pytest.raises(ActionError, match="not in degrees"):
        call("import_shapes", layer="new", geojson=collection(*text))


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "{}",
        '{"type": "Topology"}',
        '{"type": "FeatureCollection"}',
        collection(),
        collection(feature(None, name="a")),
        '{"type": "Point", "coordinates": ["a"]}',
        collection(feature(SOUTH), crs={"properties": {"name": "/etc/passwd"}}),
        collection(feature(SOUTH), crs={"properties": {"name": "EPSG:999999"}}),
    ],
)
def test_what_is_no_geojson_is_refused(call: Any, session: Any, text: str) -> None:
    before = len(session.network.shapes)
    for action, more in (("read_geojson", {}), ("import_shapes", {"layer": "x"})):
        with pytest.raises(ActionError):
            call(action, geojson=text, **more)
    assert len(session.network.shapes) == before


def test_a_single_geometry_has_no_name(call: Any) -> None:
    text = json.dumps(shapely.geometry.mapping(SOUTH))
    call("import_shapes", layer="south", geojson=text)
    assert layer(call, "south")[0] is None
    with pytest.raises(ActionError, match="no properties"):
        call("import_shapes", layer="south", geojson=text, refers_to="Bus")


def test_files_come_from_the_workspace(call: Any, session: Any) -> None:
    folder = Path(session.workspace)
    (folder / "halves.geojson").write_text(HALVES)
    assert call("read_geojson", path="halves.geojson")["total"] == 2
    with pytest.raises(ActionError, match=r"There are: halves\.geojson"):
        call("read_geojson", path="other.geojson")
    for wrong in ({"path": "../x.json"}, {"path": "halves.nc"}, {}):
        with pytest.raises(ActionError):
            call("read_geojson", **wrong)


def test_they_work_with_scenarios_and_after_saving(call: Any, session: Any) -> None:
    call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    arguments = {"layer": "half", "geojson": HALVES, "place_buses": True}
    call("import_shapes", **arguments, refers_to="region")
    call("import_shapes", **arguments, refers_to="region")
    assert layer(call, "half")[1]["North"]["count"] == 4
    call("save_network", path="halves.nc")
    saved = parts.load(Path(session.workspace) / "halves.nc")
    assert set(saved.c.buses.static.region) == {"North", "South"}
    call.confirm(call("delete_shapes", layer="half"))
    assert [each["name"] for each in call("get_shapes")["layers"]] == ["zone"]


def test_the_agent_proposes_shapes(call: Any, session: Any) -> None:
    session.preview = True
    arguments = {"layer": "half", "geojson": HALVES, "place_buses": True}
    call("import_shapes", actor="agent", **arguments, refers_to="region")
    call("delete_shapes", actor="agent", layer="zone")
    assert len(session.network.shapes) == 6
    parts_ = session.proposal.parts
    assert "New shapes half: 2" in parts_ and "Without the shapes zone" in parts_
    call("apply_proposal", version=call("get_proposal")["version"])
    assert [each["name"] for each in call("get_shapes")["layers"]] == ["half"]


DOUBLE = {"type": "Load", "attribute": "p_set", "change": "multiply", "value": 2}


def test_the_results_stay_and_get_the_shapes(call: Any, session: Any) -> None:
    call("optimize")
    call.wait_for_run()
    arguments = {"layer": "half", "geojson": HALVES, "place_buses": True}
    call("import_shapes", **arguments, refers_to="region")
    assert not session.results_outdated
    supply = call("get_analysis", metric="supply", group_by="region")
    assert {"North", "South"} <= {group["key"] for group in supply["groups"]}
    call("save_network", path="solved.nc")
    saved = parts.load(Path(session.workspace) / "solved.nc")
    assert saved.is_solved and "North half" in saved.shapes.index
    assert saved.buses.region["Munich"] == "South"
    call("undo")
    assert not session.results_outdated
    assert "region" not in session.solved.buses
    assert len(session.solved.shapes) == 6
    # A real change still counts, and undo takes it back.
    call("redo")
    call("change_many", **DOUBLE)
    assert session.results_outdated
    call("undo")
    assert not session.results_outdated
    call.confirm(call("delete_shapes", layer="zone"))
    assert not session.results_outdated and len(session.solved.shapes) == 2


def test_a_proposal_of_shapes_keeps_the_results(call: Any, session: Any) -> None:
    call("optimize")
    call.wait_for_run()
    session.preview = True
    call("import_shapes", actor="agent", layer="half", geojson=HALVES)
    call("apply_proposal", version=call("get_proposal")["version"])
    assert not session.results_outdated and len(session.solved.shapes) == 8
    call("import_shapes", actor="agent", layer="more", geojson=HALVES)
    call("change_many", actor="agent", **DOUBLE)
    call("import_shapes", actor="agent", layer="most", geojson=HALVES)
    call("apply_proposal", version=call("get_proposal")["version"])
    assert session.results_outdated


def test_undo_in_a_proposal_keeps_the_results(call: Any, session: Any) -> None:
    call("optimize")
    call.wait_for_run()
    session.preview = True
    call("import_shapes", actor="agent", layer="half", geojson=HALVES)
    call("change_many", actor="agent", **DOUBLE)
    # The human changes something meanwhile, so the steps are repeated.
    call("import_shapes", layer="more", geojson=HALVES)
    call("undo", actor="agent")
    call("apply_proposal", version=call("get_proposal")["version"])
    assert not session.results_outdated and len(session.solved.shapes) == 10


@pytest.mark.parametrize("is_group", [False, True])
def test_results_with_scenarios_get_the_labels(
    call: Any, countries: Any, session: Any, is_group: bool
) -> None:
    if is_group:
        call("edit_group", name="country")
    call("set_scenarios", weights={"windy": 0.5, "calm": 0.5})
    call("optimize")
    call.wait_for_run()
    arguments = {"layer": "half", "geojson": HALVES, "place_buses": True}
    call("import_shapes", **arguments, refers_to="country")
    assert not session.results_outdated
    call("save_network", path="solved.nc")
    call("load_network", path="solved.nc")
    assert session.solved is not None
    for n in (session.network, session.solved):
        labels = n.c.buses.static.country.xs("Munich", level="name")
        assert labels.tolist() == ["South", "South"]
    assert layer(call, "half")[1]["North"]["count"] == 4


def test_shadow_prices_of_custom_constraints_stay(
    call: Any, countries: Any, session: Any
) -> None:
    call("edit_group", name="country")
    call("optimize")
    call.wait_for_run()
    n, solved = session.network, session.solved
    solved.groups["country"].static["mu_limit"] = [1.0, 2.0]
    solved.c.generators.static["mu_budget"] = 3.0
    # A file that was opened again can have those of an older run.
    n.c.generators.static["mu_budget"] = 9.0
    n.groups["country"].static["mu_limit"] = 9.0
    arguments = {"layer": "half", "geojson": HALVES, "place_buses": True}
    call("import_shapes", **arguments, refers_to="country")
    call("undo")
    call("redo")
    assert not session.results_outdated and session.solved is not solved
    assert set(session.solved.c.generators.static.mu_budget) == {3.0}
    limits = session.solved.groups["country"].static.mu_limit
    assert limits[["N", "S"]].tolist() == [1.0, 2.0] and "South" in limits


def test_a_proposal_says_that_labels_change(
    call: Any, countries: Any, session: Any
) -> None:
    session.preview = True
    arguments = {"layer": "half", "geojson": HALVES, "place_buses": True}
    call("import_shapes", actor="agent", **arguments, refers_to="country")
    assert "7 buses with another country" in session.proposal.parts


def test_the_agent_asks_before_it_replaces_a_layer(call: Any, session: Any) -> None:
    waiting = call("import_shapes", actor="agent", layer="zone", geojson=HALVES)
    assert "Replace the layer 'zone'" in waiting["reason"]
    assert len(session.network.shapes) == 6
    call.confirm(waiting)
    assert len(session.network.shapes) == 2


def test_names_that_only_count_are_not_suggested(call: Any, session: Any) -> None:
    n = session.network
    n.add("Bus", ["0", "1"], x=1.0, y=1.0)
    n.buses["number"] = 1
    text = collection(feature(NORTH, id=0), feature(SOUTH, id=1))
    assert call("read_geojson", geojson=text)["suggested"]["refers_to"] == ""
    result = call("import_shapes", layer="a", geojson=text, refers_to="Bus")
    assert result["matched"] == 2
    arguments = {"layer": "a", "geojson": text, "place_buses": True}
    with pytest.raises(ActionError, match="no names"):
        call("import_shapes", **arguments, refers_to="number")


def test_a_few_names_are_enough_for_what_is_asked_for(call: Any) -> None:
    towns = ["Munich", "x", "y", "z", "x"]
    found = [feature(NORTH, code=i, town=town) for i, town in enumerate(towns)]
    text = collection(*found)
    assert call("import_shapes", layer="a", geojson=text, refers_to="Bus")["matched"]


def test_shapes_for_nothing_can_have_the_name_of_a_column(
    call: Any, countries: Any
) -> None:
    call("import_shapes", layer="country", geojson=HALVES, refers_to="")
    assert layer(call, "country")[0] is None


def test_lines_get_their_routes(call: Any, session: Any) -> None:
    route = shapely.LineString([(9.99, 53.55), (10.5, 53), (9.73, 52.37)])
    name = "Hamburg-Hannover"
    text = collection(feature(route, id=name), feature(route, id="another one"))
    found = call("read_geojson", geojson=text)
    assert "Line" in found["references"]
    assert found["suggested"] == {"name_property": "id", "refers_to": "Line"}
    result = call("import_shapes", layer="routes", geojson=text)
    assert (result["refers_to"], result["matched"]) == ("Line", 1)
    refers_to, routes = layer(call, "routes", with_geometry=True)
    assert refers_to == "Line"
    assert routes[name]["components"] == [{"type": "Line", "name": name}]
    assert routes[name]["geometry"]["type"] == "LineString"
    assert routes["another one"]["components"] == []


def test_lines_are_routes_even_with_the_names_of_buses(call: Any, session: Any) -> None:
    lines = session.network.lines
    route = shapely.LineString([(8, 50), (9, 51)])
    # Some names are unknown, but those of all buses are not.
    names = [name if i else "other" for i, name in enumerate(lines.index)]
    parts = [
        feature(route, bus0=bus0, bus1=bus1, name=name)
        for bus0, bus1, name in zip(lines.bus0, lines.bus1, names, strict=True)
    ]
    found = call("read_geojson", geojson=collection(*parts))
    assert found["suggested"] == {"name_property": "name", "refers_to": "Line"}
    result = call("import_shapes", layer="routes", geojson=collection(*parts))
    assert (result["refers_to"], result["matched"]) == ("Line", len(lines) - 1)
    # With a substation in the file, the user can still choose the lines.
    mixed = collection(*parts, feature(shapely.Point(8, 50), name=names[1]))
    found = call("read_geojson", geojson=mixed)
    named = next(each for each in found["properties"] if each["name"] == "name")
    assert named["matches"] == [{"refers_to": "Line", "count": len(lines) - 1}]
    assert found["suggested"] == {"name_property": "name", "refers_to": "Line"}


def test_lines_with_numbers_as_names(call: Any, session: Any) -> None:
    n = session.network
    n.add("Line", ["1", "2"], bus0="Hamburg", bus1="Munich", x=1, s_nom=1)
    route = shapely.LineString([(8, 50), (9, 51)])

    def suggested(name: str, values: list[str]) -> Any:
        ends = {"bus0": "Hamburg", "bus1": "Munich"}
        parts = [feature(route, **ends, **{name: value}) for value in values]
        return call("read_geojson", geojson=collection(*parts))["suggested"]

    is_line = {"name_property": "name", "refers_to": "Line"}
    assert suggested("name", ["1", "2"]) == is_line
    # It can be by chance, but then the lines do not stand for their first bus.
    assert suggested("OBJECTID", ["1", "2"])["refers_to"] == ""
    assert suggested("name", ["8", "9"])["refers_to"] == ""


def test_an_area_is_no_route(call: Any) -> None:
    text = collection(feature(NORTH, id="Hamburg-Hannover"))
    found = call("read_geojson", geojson=text)
    assert "Line" not in found["references"]
    assert found["suggested"]["refers_to"] == ""
