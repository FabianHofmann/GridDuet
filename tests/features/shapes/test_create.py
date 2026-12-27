from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import shapely

from gridduet.core.grid import ActionError
from gridduet.features.shapes import around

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


def test_borders_that_stand_for_nothing_belong_to_the_nearest_buses(
    call: Any, session: Any, n: Any
) -> None:
    west, middle = shapely.box(6, 54, 7, 55), shapely.box(9.5, 54, 10.5, 55)
    east, inland = shapely.box(18, 54, 20, 55), shapely.box(13, 52, 14, 53)
    seas = {"a": west, "b": middle, "c": east, "d": inland}
    add_layer(n, "sea", **seas)
    result = call("create_areas", layer="offshore", within="sea")
    found = areas(session, "offshore")
    assert set(found) == {"Hamburg", "Berlin"}
    # They are scaled and back, so not equal to the last digit.
    for bus, parts in {"Hamburg": [west, middle], "Berlin": [east, inland]}.items():
        other = found[bus].symmetric_difference(shapely.union_all(parts))
        assert other.area == pytest.approx(0, abs=1e-6)
    assert result["total_without"] == 4


def test_buses_in_a_grid() -> None:
    for seed in range(20):
        rng = np.random.default_rng(seed)
        places = rng.permutation([(x, y) for x in range(11) for y in range(45, 54)])
        places = pd.DataFrame(places[:60].astype(float), columns=["x", "y"])
        cells = around.divide(places.set_axis(places.index.map(str)), None, {}, True)
        whole = shapely.union_all(list(cells.values()))
        assert len(cells) == 60
        assert sum(x.area for x in cells.values()) == pytest.approx(whole.area)
        assert whole.area > 80


def test_a_bus_that_can_have_no_area_leaves_its_place_to_another(
    call: Any, session: Any, n: Any
) -> None:
    place = {"x": n.buses.x["Hamburg"], "y": n.buses.y["Hamburg"], "carrier": "AC"}
    n.add("Bus", "Twin", **place)
    n.buses.loc[["Hamburg", "Twin"], "country"] = ["X", "N"]
    add_layer(n, "land", "country", N=shapely.box(5, 47, 16, 56))
    result = call("create_areas", layer="parts", within="land")
    assert "Twin" in areas(session, "parts")
    assert "Hamburg" in result["without"]


def test_a_shape_of_a_bus_is_not_for_others_far_away(
    call: Any, session: Any, n: Any
) -> None:
    add_layer(n, "coast", "Bus", Hamburg=shapely.box(8, 53.8, 16, 55))
    call("create_areas", layer="offshore", within="coast")
    assert set(areas(session, "offshore")) == {"Hamburg"}


def test_only_carriers_that_work_are_offered(call: Any, n: Any) -> None:
    n.add("Bus", "EU co2", carrier="co2")
    assert call("get_shapes")["carriers"] == ["AC"]
    with pytest.raises(ActionError, match=r"outside of composites.*only: AC"):
        call("create_areas", layer="a", energy_carrier="hydrogen")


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
