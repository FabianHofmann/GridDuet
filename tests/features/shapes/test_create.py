from typing import Any

import geopandas as gpd
import pytest
import shapely

from gridduet.core.grid import ActionError

NORTH = ["Hamburg", "Berlin", "Hannover"]


def areas(session: Any, layer: str) -> dict[str, Any]:
    rows = session.network.shapes
    rows = rows[rows["type"] == layer]
    return dict(zip(rows.idx, rows.geometry, strict=True))


@pytest.fixture
def n(session: Any) -> Any:
    n = session.network
    n.buses["country"] = ["N" if bus in NORTH else "S" for bus in n.buses.index]
    return n


def add_layer(n: Any, layer: str, component: str = "", **shapes: Any) -> None:
    for name, geometry in shapes.items():
        n.add(
            "Shape",
            f"{name} {layer}",
            geometry=geometry,
            component=component,
            idx=name,
            type=layer,
        )


def test_each_point_belongs_to_the_nearest_bus(call: Any, session: Any, n: Any) -> None:
    result = call("create_areas", layer="near")
    assert (result["created"], result["energy_carrier"]) == (6, "AC")
    found = areas(session, "near")
    buses = n.buses[n.buses.carrier == "AC"]
    places = gpd.GeoSeries.from_xy(buses.x, buses.y, index=buses.index)
    assert all(found[bus].contains(places[bus]) for bus in buses.index)
    whole = shapely.union_all(list(found.values()))
    assert sum(area.area for area in found.values()) == pytest.approx(whole.area)
    # The same distance in kilometres, not in degrees.
    scale = 0.625
    for x, y in ((8, 51.5), (9.5, 49), (11.8, 53), (12, 50.5), (8.4, 52)):
        point = shapely.Point(x, y)
        distances = ((buses.x - x) * scale) ** 2 + (buses.y - y) ** 2
        owner = [bus for bus, area in found.items() if area.contains(point)]
        assert owner == [distances.idxmin()]


def test_buses_with_one_label_share_an_area(call: Any, session: Any, n: Any) -> None:
    n.buses.loc[["Munich", "Hamburg storage h2"], "country"] = ""
    result = call("create_areas", layer="land", refers_to="country")
    assert (result["created"], result["energy_carrier"]) == (2, None)
    assert {area.geom_type for area in areas(session, "land").values()} == {"Polygon"}
    assert {s["count"] for s in call("get_shapes")["layers"][1]["shapes"]} == {3, 2}


def test_no_area_crosses_a_border(call: Any, session: Any, n: Any) -> None:
    # Most of the south, and the land around Frankfurt is said to be in the north.
    n.buses.loc["Frankfurt", "country"] = "N"
    borders = {"N": shapely.box(5, 51, 16, 56), "S": shapely.box(5, 47, 16, 51)}
    add_layer(n, "land", "country", **borders)
    call("create_areas", layer="parts", within="land")
    for bus, area in areas(session, "parts").items():
        country = borders[n.buses.country[bus]]
        assert area.difference(country).area == pytest.approx(0, abs=1e-9)
    total = sum(area.area for area in areas(session, "parts").values())
    assert total == pytest.approx(sum(area.area for area in borders.values()))


def test_a_bus_of_a_country_without_a_shape_gets_nothing(
    call: Any, session: Any, n: Any
) -> None:
    add_layer(n, "land", "country", N=shapely.box(5, 47, 16, 56))
    result = call("create_areas", layer="parts", within="land")
    assert set(areas(session, "parts")) == set(NORTH)
    assert result["without"] == ["Cologne", "Frankfurt", "Munich"]


def test_a_border_that_stands_for_nothing_belongs_to_the_nearest_buses(
    call: Any, session: Any, n: Any
) -> None:
    sea = shapely.box(6, 54, 12, 55)
    add_layer(n, "sea", **{"Some sea": sea})
    call("create_areas", layer="offshore", within="sea")
    found = areas(session, "offshore")
    assert "Hamburg" in found
    assert shapely.union_all(list(found.values())).area == pytest.approx(sea.area)


def test_buses_at_one_place_or_without_a_place(call: Any, session: Any, n: Any) -> None:
    n.add(
        "Bus",
        "Hamburg H2",
        x=n.buses.x["Hamburg"],
        y=n.buses.y["Hamburg"],
        carrier="H2",
    )
    n.add("Bus", "Twin", x=n.buses.x["Hamburg"], y=n.buses.y["Hamburg"], carrier="AC")
    n.add("Bus", "Nowhere", carrier="AC")
    assert call("create_areas", layer="a")["without"] == ["Twin", "Nowhere"]
    result = call("create_areas", layer="b", energy_carrier="H2")
    assert result["created"] == 1
    assert areas(session, "b")["Hamburg H2"].area > 0


def test_what_cannot_be_created(call: Any, session: Any, n: Any) -> None:
    with pytest.raises(ActionError, match="needs a name"):
        call("create_areas", layer=" ")
    with pytest.raises(ActionError, match=r"no column 'county'.*country"):
        call("create_areas", layer="a", refers_to="county")
    with pytest.raises(ActionError, match="carrier 'heat'"):
        call("create_areas", layer="a", energy_carrier="heat")
    with pytest.raises(ActionError, match=r"no layer 'land'.*zone"):
        call("create_areas", layer="a", within="land")
    # What fails puts a copy of the network back.
    session.network.buses[["x", "y"]] = 0.0
    with pytest.raises(ActionError, match="coordinates"):
        call("create_areas", layer="a")


def test_a_layer_is_replaced_in_one_step(call: Any, session: Any, n: Any) -> None:
    before = areas(session, "zone")
    call("create_areas", layer="zone", within="zone", refers_to="country")
    assert set(areas(session, "zone")) == {"N", "S"}
    call("undo")
    assert areas(session, "zone") == before


def test_the_results_stay_current(call: Any, session: Any) -> None:
    call("optimize")
    call.wait_for_run()
    call("create_areas", layer="near")
    assert not session.results_outdated
    assert "Berlin near" in session.solved.shapes.index


def test_the_agent_cannot_replace_a_layer_unseen(call: Any, session: Any) -> None:
    before = areas(session, "zone")
    waiting = call("create_areas", actor="agent", layer="zone")
    assert areas(session, "zone") == before
    call.confirm(waiting)
    assert areas(session, "zone") != before
