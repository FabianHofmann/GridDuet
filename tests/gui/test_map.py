"""The network on the map."""

import re
from io import BytesIO
from typing import Any

import pytest
from gui_parts import (
    BREMEN,
    MUNICH,
    add,
    draw_as,
    eventually,
    in_thread,
    listed,
    map_view,
    new,
    schematic,
    switch,
    title,
    use_tool,
)
from PIL import Image, ImageColor
from playwright.sync_api import Page, expect

from gridduet.core.catalogue import CATALOGUE

pytestmark = pytest.mark.e2e


ACCENT = (194, 73, 29)


def accent_on(area: Any) -> int:
    """How many pixels have the accent colour."""
    return pixels_of(area, ACCENT)


def pixels_of(area: Any, wanted: tuple[int, ...]) -> int:
    image = Image.open(BytesIO(area.screenshot())).convert("RGB")
    return sum(
        count
        for count, color in image.getcolors(image.width * image.height) or []
        if all(abs(a - b) < 8 for a, b in zip(color, wanted, strict=True))
    )


def test_click_on_the_map_selects(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "new_network")
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    expect(listed(page, "Bus", "Bremen")).to_be_visible()
    draw_as(page, "Map")
    area = page.get_by_role("region", name="Map").first
    expect(area.locator("canvas")).to_have_count(2)
    bus = listed(page, "Bus", "Bremen")

    page.wait_for_timeout(500)
    assert accent_on(area) == 0
    area.locator(".map").click()
    expect(bus).to_have_attribute("aria-pressed", "true")
    page.wait_for_timeout(500)
    # The ring of the selected bus.
    assert accent_on(area) > 50


def test_the_map_says_what_is_under_the_pointer(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "new_network")
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    expect(listed(page, "Bus", "Bremen")).to_be_visible()
    draw_as(page, "Map")
    page.wait_for_timeout(1000)
    box = map_view(page).bounding_box()
    assert box
    middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    corner = box["x"] + box["width"] - 8, box["y"] + box["height"] - 8
    tip = page.get_by_role("tooltip")
    page.mouse.move(*middle)
    expect(tip).to_have_text("Bus Bremen")

    # At the edge of the map, too, it can be read.
    page.mouse.down()
    page.mouse.move(*corner, steps=5)
    page.wait_for_timeout(300)  # Without a pause, the map slides on.
    page.mouse.up()
    page.mouse.move(*middle)
    expect(tip).to_have_count(0)
    page.mouse.move(*corner)
    expect(tip).to_have_text("Bus Bremen")
    # Nothing covers it or cuts it off.
    tip.evaluate("e => { e.style.pointerEvents = 'auto'; }")
    shown = tip.bounding_box()
    assert shown
    for x in (shown["x"] + 9, shown["x"] + shown["width"] - 9):
        for y in (shown["y"] + 9, shown["y"] + shown["height"] - 9):
            on_top = "([x, y]) => !!document.elementFromPoint(x, y)?.closest('.tip')"
            assert page.evaluate(on_top, [x, y])
    tip.evaluate("e => { e.style.pointerEvents = ''; }")
    page.mouse.move(box["x"] - 50, box["y"] + 50)
    expect(tip).to_have_count(0)


def test_everything_at_a_bus_on_the_map_is_easy_to_click(
    server: Any, page: Page
) -> None:
    in_thread(use_tool, server, "new_network")
    values = {"bus": "Bremen", "p_nom": 1}
    names = [f"Bremen {i}" for i in range(6)]
    units = [{"type": "Generator", "name": name, "values": values} for name in names]
    in_thread(use_tool, server, "create_components", components=[BREMEN, *units])
    expect(listed(page, "Bus", "Bremen")).to_be_visible()
    draw_as(page, "Map")
    page.wait_for_timeout(1000)
    box = map_view(page).bounding_box()
    assert box
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    card = page.get_by_role("group", name="At Bremen")
    chosen = lambda: sorted(ref["name"] for ref in server.session.selection)  # noqa: E731

    # The pointer only crosses the bus.
    page.mouse.move(x, y)
    page.mouse.move(x - 200, y - 100)
    page.wait_for_timeout(500)
    expect(card).to_have_count(0)

    # It stays beside the bus, and the card stays open on the way to it.
    page.mouse.move(x + 11, y)
    expect(card.get_by_role("button")).to_have_count(7)
    row = card.get_by_role("button", name="Bremen 3")
    place = row.bounding_box()
    assert place and place["height"] >= 30
    page.mouse.move(place["x"] + 40, place["y"] + 10, steps=8)
    page.wait_for_timeout(600)
    page.mouse.down()
    page.mouse.up()
    expect(row).to_have_attribute("aria-pressed", "true")
    eventually(page, chosen, ["Bremen 3"])
    card.get_by_role("button", name="Bremen 5").click(modifiers=["ControlOrMeta"])
    eventually(page, chosen, ["Bremen 3", "Bremen 5"])

    # What the agent selects shows there, too.
    generator = {"type": "Generator", "name": "Bremen 1"}
    in_thread(use_tool, server, "select", components=[generator])
    first = card.get_by_role("button", name="Bremen 1")
    expect(first).to_have_attribute("aria-pressed", "true")
    expect(row).to_have_attribute("aria-pressed", "false")

    # It closes, and opens again.
    page.mouse.move(x - 200, y - 100)
    expect(card).to_have_count(0)
    page.mouse.move(x, y)
    expect(card).to_be_visible()
    # Escape closes only the list, which stays away until the pointer has left.
    page.keyboard.press("Escape")
    expect(card).to_have_count(0)
    page.mouse.move(x + 1, y)
    page.wait_for_timeout(500)
    expect(card).to_have_count(0)
    eventually(page, chosen, ["Bremen 1"])
    page.mouse.move(x - 200, y - 100)

    # A new line needs the bus itself.
    add(page, "Line")
    # The form takes some room, and the bus stays in the middle of the map.
    page.wait_for_timeout(500)
    box = map_view(page).bounding_box()
    assert box
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.wait_for_timeout(600)
    expect(card).to_have_count(0)
    page.mouse.click(x, y)
    form = new(page, "Line")
    expect(form.get_by_label("bus0")).to_have_value("Bremen")


def test_clicks_between_close_buses_on_the_map(server: Any, page: Page) -> None:
    # The map zooms in at most to 9, where these are about 29 pixels apart.
    places = {"west": 10.0, "east": 10.04}
    buses = [
        {"type": "Bus", "name": name, "values": {"x": x, "y": 50}}
        for name, x in places.items()
    ]
    ends = {"bus0": "west", "bus1": "east", "x": 1}
    line = {"type": "Line", "name": "short", "values": ends}
    in_thread(use_tool, server, "new_network")
    in_thread(use_tool, server, "create_components", components=[*buses, line])
    expect(listed(page, "Bus", "west")).to_be_visible()
    draw_as(page, "Map")
    page.wait_for_timeout(1000)
    box = map_view(page).bounding_box()
    assert box
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    chosen = lambda: sorted(ref["name"] for ref in server.session.selection)  # noqa: E731
    page.mouse.click(x, y)
    eventually(page, chosen, ["short"])
    # Beside the line, close to a bus.
    page.mouse.click(x - 14.5, y - 11)
    eventually(page, chosen, ["west"])
    page.keyboard.down("Control")
    page.mouse.click(x + 14.5, y)
    page.keyboard.up("Control")
    eventually(page, chosen, ["east", "west"])
    page.mouse.click(x, y - 100)
    eventually(page, chosen, [])

    # A new bus goes where the click is, also on another one.
    add(page, "Bus")
    page.wait_for_timeout(500)
    box = map_view(page).bounding_box()
    assert box
    page.mouse.click(box["x"] + box["width"] / 2 - 14.5, y)
    form = new(page, "Bus")
    expect(form.get_by_label("x", exact=True)).to_have_value(re.compile("^9.99|^10.0"))


def test_buses_in_metres_do_not_break_the_map(server: Any, page: Page) -> None:
    page.reload()
    expect(map_view(page)).to_be_visible()
    in_thread(use_tool, server, "new_network")
    metres = {"type": "Bus", "name": "Far", "values": {"x": 500100, "y": 5.9e6}}
    in_thread(use_tool, server, "create_components", components=[metres])
    expect(schematic(page).get_by_text("Far", exact=True)).to_be_visible()
    draw_as(page, "Map")
    area = page.get_by_role("region", name="Map").first
    expect(area).to_contain_text("no coordinates in degrees")
    listed(page, "Bus", "Far").click()
    expect(title(page)).to_have_text("Far")
    expect(area.locator("canvas").first).to_be_visible()


def test_the_map_is_the_default(server: Any, page: Page) -> None:
    page.reload()
    expect(map_view(page)).to_be_visible()
    expect(switch(page, "Map")).to_have_attribute("aria-pressed", "true")
    eventually(page, lambda: server.session.view.get("panel"), "map")

    # The agent gets the same when it does not choose.
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "show_overview")
    tab = page.get_by_role("tab", name="Output")
    expect(tab).to_have_attribute("aria-selected", "true")
    expect(map_view(page)).to_be_visible()
    expect(schematic(page)).to_have_count(0)
    eventually(page, lambda: server.session.view.get("drawing"), "map")

    # Both can still choose the schematic.
    in_thread(use_tool, server, "show_overview", drawing="schematic")
    expect(schematic(page)).to_be_visible()
    draw_as(page, "Map")
    expect(map_view(page)).to_be_visible()


def test_the_map_stays_where_the_user_left_it(server: Any, page: Page) -> None:
    form = new(page, "Bus")
    draw_as(page, "Map")
    area = page.get_by_role("region", name="Map").first
    page.wait_for_timeout(1000)
    box = area.bounding_box()
    assert box
    middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def place() -> tuple[float, ...]:
        """The coordinates in the middle of the map."""
        add(page, "Bus")
        page.mouse.click(*middle)
        x = form.get_by_label("x", exact=True)
        expect(x).to_have_value(re.compile(r"\d"))
        values = (
            float(x.input_value()),
            float(form.get_by_label("y", exact=True).input_value()),
        )
        page.keyboard.press("Escape")
        return values

    start = place()
    page.mouse.move(box["x"] + 100, box["y"] + 100)
    page.mouse.wheel(0, -500)
    page.wait_for_timeout(1500)
    moved = place()
    assert abs(moved[0] - start[0]) > 0.2
    page.get_by_role("tab", name="Components").click()
    page.get_by_role("tab", name="Overview").click()
    page.wait_for_timeout(1500)
    assert place() == pytest.approx(moved, abs=0.02)


def test_a_new_bus_is_placed_on_the_map(page: Page) -> None:
    form = new(page, "Bus")
    draw_as(page, "Map")
    add(page, "Bus")
    canvas = page.get_by_role("region", name="Map").locator("canvas").first
    canvas.click(position={"x": 20, "y": 200})
    expect(form.get_by_label("x", exact=True)).to_have_value(
        re.compile(r"^-?\d+\.\d{4}$")
    )
    form.get_by_role("button", name="Create").click()
    expect(title(page)).to_have_text("New bus")


def with_background(page: Page, places: dict[str, tuple[float, float]]) -> None:
    """Open the page with a map that has red names at some places, and a credit."""
    # The browser has the glyphs of these characters, so the map downloads none.
    points = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": place},
            "properties": {"name": name},
        }
        for name, place in places.items()
    ]
    credit = "OpenFreeMap © OpenMapTiles Data from OpenStreetMap"
    data = {"type": "FeatureCollection", "features": points}
    names = {
        "id": "names",
        "type": "symbol",
        "source": "places",
        "layout": {"text-field": ["get", "name"], "text-anchor": "bottom"},
        "paint": {
            "text-color": "#ff0000",
            "text-halo-color": "#ff0000",
            "text-halo-width": 2,
        },
    }
    style = {
        "version": 8,
        "sources": {"places": {"type": "geojson", "data": data, "attribution": credit}},
        "layers": [names],
    }
    page.route(
        "https://tiles.openfreemap.org/**", lambda route: route.fulfill(json=style)
    )
    page.reload()
    draw_as(page, "Map")
    expect(page.locator(".maplibregl-ctrl-attrib")).to_contain_text("OpenStreetMap")


def overlap(view: Any, first: str, second: str) -> bool:
    a, b = (view.locator(name).bounding_box() for name in (first, second))
    assert a and b
    return all(
        a[start] < b[start] + b[size] and b[start] < a[start] + a[size]
        for start, size in (("x", "width"), ("y", "height"))
    )


def test_the_background_does_not_repeat_the_name_of_a_bus(
    server: Any, page: Page
) -> None:
    berlin = server.session.network.buses.loc["Berlin", ["x", "y"]]
    far = (float(berlin.x) + 3, float(berlin.y))
    red = (240, 9, 7)  # The map makes all colours a little warmer.

    def hide_zones() -> None:
        # Their colours would change the one of the names.
        in_thread(use_tool, server, "show_shapes", layers=[])
        expect(page.get_by_role("button", name="Shapes on the map")).to_have_text(
            "No shapes"
        )

    messages: list[str] = []
    page.on("console", lambda message: messages.append(message.text))
    with_background(page, {"東西南北": far})
    hide_zones()
    page.wait_for_timeout(1500)
    assert pixels_of(map_view(page), red) > 20
    with_background(page, {"東西南北": (float(berlin.x), float(berlin.y))})
    hide_zones()
    page.wait_for_timeout(1500)
    assert pixels_of(map_view(page), red) == 0
    # An image that comes too late keeps nothing clear until the map moves.
    assert not [text for text in messages if "could not be loaded" in text]


@pytest.mark.parametrize("width", [1500, 1300, 900])
def test_nothing_covers_the_credit_of_the_background(
    server: Any, page: Page, width: int
) -> None:
    page.set_viewport_size({"width": width, "height": 950})
    with_background(page, {})
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "show_shapes", layers=["zone"], colors="price")
    view = page.locator(".drawing")
    expect(view.locator(".area-scale")).to_be_visible()
    expect(view.locator(".legend")).to_be_visible()

    credit = ".maplibregl-ctrl-attrib"
    assert not overlap(view, ".legend", credit)
    assert not overlap(view, ".area-scale", credit)
    assert not overlap(view, ".maplibregl-ctrl-group", credit)
    assert not overlap(view, ".legend", ".area-scale")

    in_thread(use_tool, server, "show_statistics", metric="supply", chart="map")
    view = page.locator(".pie-map")
    expect(view.locator(credit)).to_contain_text("OpenStreetMap")
    expect(view.locator(".map-scale")).to_be_visible()
    assert not overlap(view, ".map-scale", credit)
    assert not overlap(view, ".maplibregl-ctrl-group", credit)


@pytest.mark.parametrize("size", [(1500, 950), (1100, 620), (900, 950)])
def test_no_bus_of_the_map_is_behind_the_buttons(
    server: Any, page: Page, size: tuple[int, int]
) -> None:
    page.set_viewport_size({"width": size[0], "height": size[1]})
    in_thread(use_tool, server, "optimize")
    expect(page.locator(".run")).to_contain_text("Solved", timeout=60_000)
    draw_as(page, "Map")
    blue_of_buses = ImageColor.getrgb(CATALOGUE["Bus"].color)
    hamburg = {"type": "Bus", "name": "Hamburg"}
    for tab in ("Input", "Output"):
        page.get_by_role("tab", name=tab).click()
        for components in ([], [hamburg, MUNICH]):
            in_thread(use_tool, server, "look_at", components=components)
            page.wait_for_timeout(1000)
            area = map_view(page).bounding_box()
            above = page.locator(".corner").bounding_box()
            image = Image.open(BytesIO(page.screenshot())).convert("RGB")
            # Hamburg is the northernmost bus. Nothing else here has this colour.
            blue = [
                y
                for y in range(int(area["y"]), int(area["y"] + area["height"]))
                for x in range(int(area["x"]), int(area["x"] + area["width"]))
                if image.getpixel((x, y)) == blue_of_buses
            ]
            name_height = 20
            assert min(blue) > above["y"] + above["height"] + name_height


def test_a_composite_on_the_map(server: Any, page: Page) -> None:
    draw_as(page, "Map")
    page.wait_for_timeout(1000)
    expect(page.get_by_role("button", name="1 composite folded")).to_be_visible()
    before = map_view(page).screenshot()
    in_thread(use_tool, server, "look_at", open_composites="all")
    expect(page.get_by_role("button", name="Fold 1 composite")).to_be_visible()
    page.wait_for_timeout(500)
    assert map_view(page).screenshot() != before


def test_areas_on_the_map(server: Any, page: Page) -> None:
    draw_as(page, "Map")
    button = page.get_by_role("button", name="Shapes on the map")
    expect(button).to_have_text("Shapes")
    view = server.session
    eventually(
        page,
        lambda: view.view.get("shapes"),
        {"layers": ["zone"], "colors": "layer"},
    )
    page.wait_for_timeout(500)
    plain = map_view(page).screenshot()
    button.click()
    chosen = page.get_by_role("group", name="Shapes on the map")
    chosen.get_by_role("combobox").select_option("demand")
    page.keyboard.press("Escape")
    expect(map_view(page).locator(".area-scale")).to_contain_text("Demand: 16.2")
    assert map_view(page).screenshot() != plain

    # A click beside all buses selects the one of this zone, and another one nothing.
    box = map_view(page).bounding_box()
    assert box
    middle = box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.68
    page.mouse.move(*middle)
    expect(page.get_by_role("tooltip")).to_contain_text("Bus Frankfurt, Demand")
    page.mouse.click(*middle)
    frankfurt = [{"type": "Bus", "name": "Frankfurt"}]
    eventually(page, lambda: view.selection, frankfurt)
    # Only a page that knows what is selected clears it with the next click.
    chosen = listed(page, "Bus", "Frankfurt")
    expect(chosen).to_have_attribute("aria-pressed", "true")
    page.wait_for_timeout(500)
    page.mouse.click(*middle)
    eventually(page, lambda: view.selection, [])

    # The agent does the same, also from another tab.
    page.get_by_role("tab", name="Components").click()
    in_thread(use_tool, server, "show_shapes", layers=[])
    expect(button).to_have_text("No shapes")
    expect(map_view(page).locator(".area-scale")).to_have_count(0)
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    assert view.run.status == "solved"
    in_thread(use_tool, server, "show_shapes", layers=["zone"], colors="price")
    expect(button).to_have_text("Shapes: Price")
    expect(map_view(page).locator(".area-scale")).to_contain_text("Price")
    expect(page.get_by_role("tab", name="Output")).to_have_attribute(
        "aria-selected", "true"
    )
    in_thread(use_tool, server, "show_overview", snapshot=18)
    expect(map_view(page).locator(".area-scale")).to_contain_text("Price at 06-01")


def test_areas_show_a_new_price_while_the_results_load(server: Any, page: Page) -> None:
    def later(route: Any) -> None:
        page.wait_for_timeout(1500)
        route.continue_()

    page.route("**/api/actions/get_results", later)
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "show_shapes", colors="price")
    expect(map_view(page).locator(".area-scale")).to_contain_text("Price")
    shapes = {"layers": ["zone"], "colors": "price"}
    eventually(page, lambda: server.session.view.get("shapes"), shapes)
    # A comparison has colours of its own, and the agent knows that.
    in_thread(use_tool, server, "set_scenarios", weights={"calm": 0.5, "wind": 0.5})
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "show_changes")
    expect(page.locator(".legend")).to_contain_text("calm → wind", timeout=60_000)
    eventually(
        page,
        lambda: server.session.view.get("shapes"),
        {"layers": ["zone"], "colors": "layer"},
    )


def test_a_selected_energy_carrier_has_its_own_colour(server: Any, page: Page) -> None:
    # No carrier of the example has it, and no part of the app.
    teal = {"type": "Carrier", "name": "AC", "values": {"color": "#00a0a0"}}
    in_thread(use_tool, server, "update_components", components=[teal])
    draw_as(page, "Map")
    page.wait_for_timeout(1000)
    area = map_view(page)
    color = (0, 160, 160)
    assert pixels_of(area, color) == 0
    group = {"group": "bus_carrier", "label": "AC"}
    in_thread(use_tool, server, "select", groups=[group])
    page.wait_for_timeout(700)
    # All lines, and no mark around each.
    assert pixels_of(area, color) > 500
    marks = accent_on(area)

    # Together with one of its buses, all of it stays, and only the bus has a mark.
    in_thread(use_tool, server, "select", groups=[group], components=[MUNICH])
    page.wait_for_timeout(700)
    assert pixels_of(area, color) > 500
    assert accent_on(area) > marks

    in_thread(use_tool, server, "select", components=[MUNICH])
    page.wait_for_timeout(700)
    assert pixels_of(area, color) == 0
    assert accent_on(area) > marks + 50


def test_a_new_wind_farm_gets_a_profile(server: Any, page: Page) -> None:
    page.keyboard.press("Control+k")
    page.keyboard.type("add generator")
    page.keyboard.press("Enter")
    form = page.get_by_role("form", name="New Generator")
    form.get_by_label("bus", exact=True).select_option("Berlin")
    form.get_by_label("carrier", exact=True).fill("wind")
    create = form.get_by_role("button", name="Create")
    # Without a profile, it is created, but the user hears about it.
    create.click()
    notice = page.get_by_label("What has just happened")
    expect(notice).to_contain_text("Berlin generator has no profile")
    notice.get_by_role("button", name="Give it a profile").click()
    expect(page.get_by_role("dialog")).to_contain_text("p_max_pu")
    page.keyboard.press("Escape")

    page.keyboard.press("Control+k")
    page.keyboard.type("add generator")
    page.keyboard.press("Enter")
    form.get_by_label("bus", exact=True).select_option("Munich")
    form.get_by_label("carrier", exact=True).fill("wind")
    form.get_by_role("button", name="Use its profile and costs").click()
    expect(form.get_by_label("like")).to_have_value("Hamburg wind")
    create.click()
    expect(form).to_be_hidden()
    n = server.session.network
    wind = n.generators_t.p_max_pu
    assert (wind["Munich generator"] == wind["Hamburg wind"]).all()


@pytest.mark.parametrize("way", ["cancel", "click and cancel", "type", "other view"])
def test_the_map_shows_buses_that_are_far_away(
    server: Any, page: Page, way: str
) -> None:
    in_thread(use_tool, server, "new_network")
    steps = page.get_by_role("region", name="First steps")
    steps.get_by_role("button", name="Add a bus").click()
    form = new(page, "Bus")
    # Far from where the empty map is.
    if way == "type":
        form.get_by_label("x", exact=True).fill("-65")
        form.get_by_label("y", exact=True).fill("-35")
        form.get_by_role("button", name="Create").click()
    else:
        if way == "click and cancel":
            map_view(page).click()
            expect(form.get_by_label("x", exact=True)).not_to_have_value("0")
        form.get_by_role("button", name="Cancel").click()
        far = [
            {"type": "Bus", "name": name, "values": {"x": x, "y": -35}}
            for name, x in [("West", -65), ("East", -60)]
        ]
        if way == "other view":
            draw_as(page, "Schematic")
        in_thread(use_tool, server, "create_components", components=far)
        if way == "other view":
            steps.get_by_role("button", name="Add a generator").click()
            new(page, "Generator")
            switch(page, "Map").click()
    blue_of_buses = ImageColor.getrgb(CATALOGUE["Bus"].color)
    eventually(page, lambda: pixels_of(map_view(page), blue_of_buses) > 20, True)
