import asyncio
import json
import os
import re
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from io import BytesIO
from pathlib import Path
from typing import Any

import pypsa
import pytest
from fake_speech import FakeSpeech
from PIL import Image, ImageColor
from playwright.sync_api import Page, Route, expect, sync_playwright

from gridduet.core import registry
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.panels import PANELS
from gridduet.core.settings import read
from gridduet.transport.server import FRONTEND

pytestmark = pytest.mark.e2e
expect.set_options(timeout=20_000)

ATTACHED = ("Bus", "Line", "Generator", "Load", "Store")
MUNICH = {"type": "Bus", "name": "Munich"}
BREMEN = {"type": "Bus", "name": "Bremen", "values": {"x": 8.8, "y": 53.08}}


@pytest.fixture
def page(server: Any) -> Iterator[Page]:
    assert FRONTEND.is_dir(), "Build it first: npm --prefix frontend run build"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH")
        )
        page = browser.new_page(viewport={"width": 1500, "height": 950})
        problems: list[str] = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.goto(f"{server.url}/#token={server.access.human_token}")
        # The app starts with the map. The schematic has elements that tests can find.
        draw_as(page, "Schematic")
        expect(schematic(page).get_by_text("Berlin", exact=True)).to_be_visible()
        yield page
        browser.close()
        assert not problems


def schematic(page: Page) -> Any:
    return page.get_by_role("region", name="Schematic")


def map_view(page: Page) -> Any:
    return page.locator("section[aria-label=Map]")


def draw_as(page: Page, name: str) -> None:
    """Draw the network in the open view as a map or as a schematic."""
    if not switch(page, name).is_visible():
        page.get_by_role("tab", name="Overview").click()
    switch(page, name).click()


def switch(page: Page, name: str) -> Any:
    group = page.get_by_role("group", name="Draw the network as")
    return group.get_by_role("button", name=name)


def explorer(page: Page) -> Any:
    return page.get_by_role("navigation", name="Groups and components")


def listed(page: Page, type_: str, name: str) -> Any:
    """A component in the panel on the left. This opens the list of its type."""
    fold = explorer(page).get_by_role("region", name=type_, exact=True)
    toggle = fold.locator(".toggle")
    # A list can open by itself at the same time, and the click then closes it again.
    for _ in range(3):
        if toggle.get_attribute("aria-expanded") == "true":
            break
        toggle.click()
        page.wait_for_timeout(200)
    return fold.get_by_role("button", name=name, exact=True)


def title(page: Page) -> Any:
    """What the overview of the inputs or of the results is about."""
    return page.locator(".scope strong")


def menu_of(page: Page) -> Any:
    """Open the menu of what is selected."""
    page.get_by_role("button", name="More for the selection").click()
    return page.get_by_role("dialog", name="Selection", exact=True)


def new(page: Page, type_: str) -> Any:
    return page.get_by_role("form", name=f"New {type_}", exact=True)


def add(page: Page, type_: str) -> None:
    is_group = type_ in {"Carrier", "GlobalConstraint"}
    menu = f"Add to the {'groups' if is_group else 'components'}"
    explorer(page).get_by_role("button", name=menu).click()
    explorer(page).locator(".menu-list").get_by_role(
        "button", name=type_, exact=True
    ).click()


def use_tool(server: Any, tool: str, /, **arguments: Any) -> None:
    async def run() -> None:
        async with server.agent() as agent:
            await agent.call_tool(tool, arguments)

    asyncio.run(run())


def eventually(page: Page, read: Callable[[], Any], wanted: Any) -> None:
    """Wait for the server, which saves what is typed after the page shows it."""
    for _ in range(100):
        if read() == wanted:
            return
        page.wait_for_timeout(100)
    assert read() == wanted


def in_thread(function: Any, *args: Any, **kwargs: Any) -> None:
    with ThreadPoolExecutor(1) as pool:
        pool.submit(function, *args, **kwargs).result()


def test_change_via_mcp_appears_in_the_open_gui(server: Any, page: Page) -> None:
    expect(page.get_by_text("Bremen")).to_have_count(0)
    page.get_by_role("tab", name="Log", exact=True).click()
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    expect(listed(page, "Bus", "Bremen")).to_be_visible()
    expect(schematic(page).get_by_text("Bremen", exact=True)).to_be_visible()
    row = page.get_by_role("row", name="Create Bus 'Bremen'")
    expect(row).to_contain_text("Agent")


def test_agent_and_human_share_the_selection(server: Any, page: Page) -> None:
    ref = {"type": "Bus", "name": "Munich"}
    in_thread(use_tool, server, "select", components=[ref])
    bus = listed(page, "Bus", "Munich")
    expect(bus).to_have_attribute("aria-pressed", "true")
    expect(schematic(page).locator(".busbar", has_text="Munich")).to_have_attribute(
        "data-selected", "true"
    )
    schematic(page).get_by_role("button", name="Berlin lignite").click()
    expect(title(page)).to_have_text("Berlin lignite")
    assert server.session.selection == [{"type": "Generator", "name": "Berlin lignite"}]


def test_agent_deletion_waits_for_the_human(server: Any, page: Page) -> None:
    ref = {"type": "Load", "name": "Berlin load"}
    load = listed(page, "Load", "Berlin load")
    dialog = page.get_by_role("dialog", name="Confirmation")

    in_thread(use_tool, server, "delete_components", components=[ref])
    expect(dialog).to_contain_text("The agent asks")
    dialog.get_by_role("button", name="Deny").click()
    expect(dialog).to_be_hidden()
    expect(load).to_be_visible()

    in_thread(use_tool, server, "delete_components", components=[ref])
    dialog.get_by_role("button", name="Confirm").click()
    expect(load).to_have_count(0)


def test_human_creates_edits_undoes_and_saves(server: Any, page: Page) -> None:
    add(page, "Load")
    form = new(page, "Load")
    form.get_by_label("name").fill("Station")
    form.get_by_label("bus", exact=True).select_option("Berlin")
    form.get_by_label("p_set MW").fill("12.5")
    form.get_by_role("button", name="Create").click()
    expect(form).to_have_count(0)
    expect(title(page)).to_have_text("Station")
    assert server.session.network.loads.at["Station", "p_set"] == 12.5

    # From the overview to its first number in the table.
    page.get_by_role("button", name="Edit the selection").click()
    cell = page.get_by_label("p_set of Station", exact=True)
    expect(cell).to_be_focused()
    cell.fill("many")
    cell.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("needs a number")
    cell.fill("20")
    cell.press("Enter")
    page.get_by_role("tab", name="Log", exact=True).click()
    expect(page.get_by_role("row", name="Edit Load 'Station'")).to_have_count(2)
    page.get_by_role("button", name="Undo").click()
    expect(cell).to_have_value("12.5")

    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_label("File name").fill("mine")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_role("banner")).not_to_contain_text("unsaved changes")
    assert (server.session.workspace / "mine.nc").is_file()


def accent_on(area: Any) -> int:
    """How many pixels have the accent colour."""
    image = Image.open(BytesIO(area.screenshot())).convert("RGB")
    accent = (194, 73, 29)
    return sum(
        count
        for count, color in image.getcolors(image.width * image.height) or []
        if all(abs(a - b) < 8 for a, b in zip(color, accent, strict=True))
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


def test_what_is_not_selected_fades(server: Any, page: Page) -> None:
    faded = schematic(page).locator('[data-faded="true"]')
    line = schematic(page).get_by_role("group", name="Line Berlin-Munich")
    path = line.locator(".react-flow__edge-path")
    munich = schematic(page).locator(".bus-card").filter(has_text="Munich solar")
    berlin = schematic(page).locator(".bus-card").filter(has_text="Berlin lignite")
    expect(faded).to_have_count(0)

    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(munich).to_have_attribute("data-faded", "false")
    expect(munich.locator(".busbar")).to_have_attribute("data-faded", "false")
    expect(munich.locator(".asset").first).to_have_attribute("data-faded", "true")
    expect(berlin).to_have_css("opacity", "0.22")
    expect(path).to_have_css("opacity", "0.22")
    # The selection keeps its colour.
    busbar = munich.locator(".busbar")
    expect(busbar).to_have_css("background-color", "rgb(47, 77, 110)")

    # While a line is drawn, all buses can be clicked.
    add(page, "Line")
    expect(faded).to_have_count(0)
    page.keyboard.press("Escape")

    listed(page, "Line", "Berlin-Munich").click()
    expect(path).to_have_css("opacity", "1")
    expect(munich).to_have_attribute("data-faded", "true")
    # A carrier alone is not drawn, so nothing else fades for it.
    gas = {"type": "Carrier", "name": "gas"}
    in_thread(use_tool, server, "select", components=[gas])
    expect(faded).to_have_count(0)
    expect(path).to_have_css("opacity", "1")

    # With the results, a bus stands for everything at it, as in the numbers below.
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "show_overview", drawing="schematic")
    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(page.get_by_role("slider", name="Snapshot")).to_be_visible()
    expect(berlin).to_have_css("opacity", "0.22")
    expect(path).to_have_css("opacity", "1")
    expect(munich.locator('[data-faded="true"]')).to_have_count(0)


def test_far_away_only_the_colours_fade(server: Any, page: Page) -> None:
    session = server.session
    with session.lock:
        session.add_network(large_network(), None)
    session.publish()
    draw_as(page, "Schematic")
    view = schematic(page)
    cards = view.locator(".bus-card")
    expect(cards).to_have_count(400)
    edges = view.locator(".react-flow__edge")
    # The library draws a branch only where it finds the handles of both cards.
    expect(edges).to_have_count(len(session.network.lines) + len(session.network.links))
    first = session.network.lines.iloc[0]
    bus, line = {"type": "Bus", "name": first.bus0}, first.name
    in_thread(use_tool, server, "select", components=[bus])
    expect(view.locator('.bus-card[data-faded="false"]')).to_have_count(1)
    # Thousands of elements with an opacity of their own take the browser seconds.
    pale = view.locator('.bus-card[data-faded="true"]').first
    expect(pale).to_have_css("opacity", "1")
    name = pale.locator(".far-name")
    expect(name).to_have_css("background-color", re.compile(r"/ 0\.22\)$"))
    path = view.get_by_role("group", name=f"Line {line}", exact=True)
    path = path.locator(".react-flow__edge-path")
    expect(path).to_have_css("stroke-opacity", "0.22")
    selected = {"type": "Line", "name": line}
    in_thread(use_tool, server, "select", components=[selected])
    expect(path).to_have_css("stroke-opacity", "1")


def large_network() -> pypsa.Network:
    n = pypsa.Network(name="Grid of 400")
    buses = [f"bus {i}" for i in range(400)]
    n.add("Bus", buses, x=[i % 20 for i in range(400)], y=[i // 20 for i in range(400)])
    n.add("Line", buses[1:], suffix=" line", bus0=buses[:-1], bus1=buses[1:], x=1)
    for i in range(10):
        n.add("Generator", f"wind {i}", bus="bus 7", p_nom=1)
    n.add("Link", ["up", "down"], bus0=["bus 7", "bus 9"], bus1=["bus 9", "bus 7"])
    return n


def test_a_large_network_fits_into_the_views(server: Any, page: Page) -> None:
    server.session.workspace.mkdir(exist_ok=True)
    large_network().export_to_netcdf(server.session.workspace / "large.nc")
    in_thread(use_tool, server, "load_network", path="large.nc")
    expect(page.get_by_role("banner")).to_contain_text("Grid of 400")
    # All buses are in view, so all are drawn.
    expect(schematic(page).locator(".bus-card")).to_have_count(400)

    components = explorer(page)
    expect(components.get_by_role("button", name="bus 0", exact=True)).to_be_hidden()
    components.get_by_role("searchbox").fill("bus 39")
    components.get_by_role("button", name="bus 399", exact=True).click()
    expect(title(page)).to_have_text("bus 399")
    expect(schematic(page).locator('.bus-card[data-selected="true"]')).to_have_text(
        "bus 399"
    )


def test_a_crowded_bus_groups_its_components(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "new_network")
    n = large_network()
    n.remove("Bus", n.buses.index.difference(["bus 7", "bus 9"]))
    n.remove("Line", n.lines.index)
    n.export_to_netcdf(server.session.workspace / "small.nc")
    in_thread(use_tool, server, "load_network", path="small.nc")
    schematic(page).get_by_role("button", name="10 generators").click()
    expect(title(page)).to_contain_text("8 more")
    menu_of(page).get_by_title("Generator: select only wind 3").click()
    expect(title(page)).to_have_text("wind 3")
    page.keyboard.press("Escape")

    # Both links can be reached, although they connect the same buses.
    for name in ["up", "down"]:
        branch = schematic(page).get_by_role("group", name=f"Link {name}")
        box = branch.locator(".react-flow__edge-path").bounding_box()
        middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.click(*middle)
        expect(title(page)).to_have_text(name)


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


def test_optimize_and_explain_the_results(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Output").click()
    expect(page.get_by_text("No results yet")).to_be_visible()
    page.get_by_role("main").get_by_role("button", name="Optimize", exact=True).click()
    expect(page.get_by_role("status")).to_contain_text("Solved", timeout=60_000)

    expect(page.get_by_text("Total cost")).to_be_visible()
    page.get_by_role("button", name="By technology").click()
    page.get_by_role("row", name="gas Generator").get_by_role("button").click()
    expect(title(page)).to_have_text("Frankfurt gas and Munich gas")

    # The numbers of one component, and beside them its values over time.
    page.get_by_role("button", name="Show the whole network").click()
    page.get_by_role("button", name="By component").click()
    page.get_by_role("row", name="Munich battery").get_by_role("button").click()
    explain = page.get_by_role("button", name="Explain", exact=True)
    explain.click()
    expect(page.get_by_role("img", name="Stored energy")).to_be_visible()
    explain.click()
    expect(page.get_by_role("img", name="Stored energy")).to_have_count(0)

    page.get_by_role("button", name="Over time", exact=True).click()
    chart = page.get_by_role("img", name="Supply and demand")
    expect(chart.locator(".area").first).to_be_visible()
    schematic(page).get_by_text("Hannover", exact=True).click()
    expect(page.get_by_role("cell", name="Net import")).to_be_visible()


def test_the_overview_follows_the_selection(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    page.get_by_role("tab", name="Output").click()
    panel = page.locator(".overview")
    key = panel.locator(".key")
    expect(panel.get_by_text("Whole network", exact=True)).to_be_visible()
    expect(key.get_by_role("cell", name="lignite")).to_be_visible()

    # A bus stands for everything at it, in the numbers and in the drawing.
    listed(page, "Bus", "Munich").click()
    expect(panel.get_by_text("Munich", exact=True)).to_be_visible()
    expect(key.get_by_role("cell", name="solar")).to_be_visible()
    expect(key.get_by_role("cell", name="Net import")).to_be_visible()
    expect(key.get_by_role("cell", name="lignite")).to_have_count(0)
    card = schematic(page).locator(".bus-card").filter(has_text="Munich solar")
    expect(card.locator('[data-faded="true"]')).to_have_count(0)
    berlin = schematic(page).locator(".bus-card").filter(has_text="Berlin lignite")
    expect(berlin).to_have_attribute("data-faded", "true")

    # So do the tables, and a group has its name.
    panel.get_by_role("button", name="By component").click()
    expect(panel.get_by_role("row", name="Munich gas")).to_be_visible()
    expect(panel.get_by_role("row", name="Berlin lignite")).to_have_count(0)
    in_thread(
        use_tool, server, "select", groups=[{"group": "carrier", "label": "lignite"}]
    )
    expect(panel.get_by_text("lignite", exact=True)).to_be_visible()
    expect(panel.get_by_role("row", name="Berlin lignite")).to_be_visible()
    panel.get_by_role("button", name="By technology").click()
    expect(panel.locator("tbody tr")).to_have_count(1)

    # The agent hears what the chart shows.
    panel.get_by_role("button", name="Over time").click()
    page.wait_for_timeout(500)
    assert server.session.view["overview"] == {
        "view": "time",
        "span": "All",
        "explained": False,
    }

    # The results know what was at a bus when they were found.
    listed(page, "Bus", "Munich").click()
    panel.get_by_role("button", name="By component").click()
    server.session.preview = False
    gas = {"type": "Generator", "name": "Munich gas"}
    moved = gas | {"values": {"bus": "Berlin"}}
    in_thread(use_tool, server, "update_components", components=[moved])
    expect(page.get_by_role("tab", name="Output")).to_contain_text("outdated")
    expect(panel.get_by_role("row", name="Munich gas")).to_be_visible()

    # What has no numbers says why.
    panel.get_by_role("button", name="Over time").click()
    listed(page, "Line", "Berlin-Munich").click()
    expect(panel.get_by_text("only pass energy on")).to_be_visible()
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    listed(page, "Bus", "Bremen").click()
    expect(panel.get_by_text("Bremen is not part of these results")).to_be_visible()

    panel.get_by_role("button", name="Show the whole network").click()
    expect(key.get_by_role("cell", name="lignite")).to_be_visible()


def test_the_inputs_have_statistics_without_a_run(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    page.get_by_role("tab", name="Statistics").click()
    area = page.get_by_role("region", name="Statistics of the inputs")
    bars = area.get_by_role("figure", name="Installed capacity")
    expect(bars.get_by_role("button", name="wind")).to_contain_text("6")

    # A click on a bar selects what is behind it, and the chart follows each edit.
    bars.get_by_role("button", name="lignite").locator(".bars-name").click()
    eventually(page, lambda: len(server.session.selection), 2)
    wind = {"type": "Generator", "name": "Hamburg wind", "values": {"p_nom": 9000}}
    show("update_components", components=[wind])
    expect(bars.get_by_role("button", name="wind")).to_contain_text("9")

    area.get_by_role("button", name="Demand", exact=True).click()
    expect(area.get_by_label("Group by")).to_have_value("bus")
    area.get_by_label("Chart", exact=True).select_option("Over time")
    demand = area.get_by_role("img", name="Demand over time")
    expect(demand.locator(".area")).to_have_count(6)
    # There is no moment of the results to go to.
    demand.click()
    page.wait_for_timeout(300)
    assert "error" not in page.locator("body").inner_text().lower()
    area.get_by_role("button", name="Availability", exact=True).click()
    lines = area.get_by_role("img", name="Availability over time")
    expect(lines.locator(".line")).to_have_count(2)

    # Each request goes to its own tab, and each tab keeps its choices.
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply")
    results = page.get_by_role("region", name="Statistics", exact=True)
    expect(results.get_by_role("heading", name="Supply")).to_be_visible()
    show("show_statistics", metric="marginal_cost", group_by="name")
    expect(area.get_by_role("heading", name="Marginal cost")).to_be_visible()
    page.wait_for_timeout(500)
    view = server.session.view
    assert view["panel"] == "input_statistics"
    # Both follow the same selection.
    listed(page, "Bus", "Munich").click()
    expect(area.get_by_role("note")).to_contain_text("Only Munich")
    assert view["statistics"]["metric"] == "marginal_cost"
    page.get_by_role("tab", name="Output").click()
    expect(results.get_by_role("heading", name="Supply")).to_be_visible()


def test_each_statistics_tab_takes_its_requests(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    # Both reach the page at once, so the tab of the first one does not open.
    with server.session.lock:
        for metric in ("demand", "supply"):
            server.session.show("show_statistics", metric=metric)
    server.session.publish()
    results = page.get_by_role("region", name="Statistics", exact=True)
    expect(results.get_by_role("heading", name="Supply")).to_be_visible()
    show("show_statistics", metric="price")
    expect(results.get_by_role("heading", name="Price")).to_be_visible()
    page.get_by_role("tab", name="Input").click()
    page.get_by_role("tab", name="Statistics").click()
    area = page.get_by_role("region", name="Statistics of the inputs")
    expect(area.get_by_role("heading", name="Demand")).to_be_visible()


def test_the_inputs_of_one_day_and_one_period(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("new_network", hours=72)
    load = {"type": "Load", "name": "town", "values": {"bus": "b", "p_set": 5}}
    show("create_components", components=[{"type": "Bus", "name": "b"}, load])
    show("show_statistics", metric="demand", chart="time", snapshot=30, span="Day")
    area = page.get_by_role("region", name="Statistics of the inputs")
    slider = area.get_by_role("slider", name="Day")
    expect(slider).to_have_attribute("aria-valuetext", "Day 2 of 3")
    slider.press("ArrowRight")
    expect(area).to_contain_text("Day 3 of 3")
    page.wait_for_timeout(500)
    assert server.session.view["statistics"]["snapshot"] == 48

    show("set_investment_periods", years=[2030, 2040])
    choice = page.get_by_role("group", name="Period")
    choice.get_by_role("button", name="2040").click()
    expect(choice.get_by_role("button", name="2040")).to_have_attribute(
        "aria-pressed", "true"
    )
    expect(area.get_by_role("img", name="Demand over time")).to_be_visible()


def test_the_statistics_follow_the_selection(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="net_balance")
    area = page.get_by_role("region", name="Statistics")
    note = area.get_by_role("note", name="Selection")
    bars = area.get_by_role("figure").get_by_role("button")
    everything = note.get_by_role("button", name="Show the whole network")
    only = note.get_by_role("button", name="Only the selection")
    expect(note).to_contain_text("Shows the whole network")
    expect(everything).to_have_count(0)
    expect(bars.filter(has_text="lignite")).to_have_count(1)

    # A click on the left is enough, also for a group.
    listed(page, "Bus", "Munich").click()
    expect(note).to_contain_text("Only Munich")
    expect(bars.filter(has_text="solar")).to_have_count(1)
    expect(bars.filter(has_text="lignite")).to_have_count(0)
    show("select", groups=[{"group": "carrier", "label": "lignite"}])
    expect(note).to_contain_text("Only lignite")
    expect(bars).to_have_count(1)

    # One click resets it, together with the selection.
    everything.click()
    expect(note).to_contain_text("Shows the whole network")
    expect(bars.filter(has_text="solar")).to_have_count(1)
    assert server.session.selection == []

    # A click on the chart keeps it, until something else is selected.
    count = bars.count()
    bars.filter(has_text="lignite").locator(".bars-name").click()
    expect(only).to_have_attribute("title", re.compile("Berlin lignite and"))
    expect(bars).to_have_count(count)
    page.wait_for_timeout(500)
    assert len(server.session.selection) == 2
    assert server.session.view["statistics"]["components"] is None
    only.click()
    expect(note).to_contain_text("Only Berlin lignite and Cologne lignite")
    expect(bars).to_have_count(1)
    # The same selection counts if it is made on the left.
    everything.click()
    bars.filter(has_text="lignite").locator(".bars-name").click()
    expect(only).to_be_visible()
    show("select", groups=[{"group": "carrier", "label": "lignite"}])
    expect(note).to_contain_text("Only lignite")
    expect(bars).to_have_count(1)
    listed(page, "Bus", "Munich").click()
    expect(bars.filter(has_text="solar")).to_have_count(1)
    solar = bars.filter(has_text="solar").locator(".bars-name")
    # What the chart shows is no part of what is picked in it, also taken back.
    solar.click(modifiers=["ControlOrMeta"])
    expect(only).to_have_attribute("title", re.compile("Munich solar"))
    solar.click(modifiers=["ControlOrMeta"])
    expect(only).to_have_count(0)
    expect(note).to_contain_text("Only Munich")
    solar.click()
    expect(note).to_contain_text("Only Munich")
    expect(only).to_have_attribute("title", re.compile("Munich solar"))
    # Selected again on the left, after something else, it counts.
    listed(page, "Bus", "Hamburg").click()
    expect(note).to_contain_text("Only Hamburg")
    listed(page, "Generator", "Munich solar").click()
    expect(note).to_contain_text("Only Munich solar")
    expect(only).to_have_count(0)

    # What has nothing in the chart says so beside the way back.
    area.get_by_role("button", name="Curtailment").click()
    listed(page, "Line", "Berlin-Munich").click()
    expect(note).to_contain_text("No curtailment for Berlin-Munich")
    expect(everything).to_be_visible()
    # Its two ends cancel out in total, but not on the map.
    show("show_statistics", metric="curtailment", chart="map")
    expect(note).to_contain_text("No curtailment for Berlin-Munich")
    expect(area.get_by_text("no coordinates")).to_have_count(0)
    show("show_statistics", metric="energy_balance", chart="map")
    expect(note).to_contain_text("Only Berlin-Munich")

    # The agent can do the same.
    show("show_statistics", metric="supply", components=[MUNICH])
    expect(note).to_contain_text("Only Munich")
    assert server.session.selection == [MUNICH]
    show("show_statistics", metric="supply", chart="time")
    expect(note).to_contain_text("Only Munich")
    page.wait_for_timeout(500)
    assert server.session.view["statistics"]["components"] == [MUNICH]
    show("show_statistics", metric="supply", components=[])
    expect(note).to_contain_text("Shows the whole network")


def test_an_energy_carrier_is_selected_on_the_left(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply")
    area = page.get_by_role("region", name="Statistics")
    note = area.get_by_role("note", name="Selection")
    expect(area.get_by_label("Energy carrier")).to_have_count(0)
    mixed = area.get_by_text("Adds up AC and hydrogen")
    expect(mixed).to_be_visible()
    bars = area.get_by_role("figure").get_by_role("button")
    expect(bars.filter(has_text="wind")).to_have_count(1)
    tree = explorer(page).get_by_role("region", name="Energy carrier")
    tree.get_by_role("button", name="hydrogen", exact=True).click()
    expect(note).to_contain_text("Only hydrogen")
    expect(bars).to_have_count(1)
    expect(mixed).to_have_count(0)
    # What is stored and used again cancels out, unless each component is apart.
    show("show_statistics", metric="net_balance")
    expect(note).to_contain_text("the net balance is zero for hydrogen")
    area.get_by_label("Group by").select_option("name")
    expect(bars).to_have_count(2)
    show("show_statistics", metric="supply")
    # Side by side, they are not added up.
    note.get_by_role("button", name="Show the whole network").click()
    area.get_by_label("Group by").select_option("bus_carrier")
    expect(bars).to_have_count(2)
    expect(mixed).to_have_count(0)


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


def test_a_network_without_coordinates_starts_with_the_schematic(
    server: Any, page: Page
) -> None:
    show = partial(in_thread, use_tool, server)
    page.reload()
    expect(map_view(page)).to_be_visible()
    cities = server.session.document.id
    # An untouched example would make room for the new network.
    show("update_components", components=[{**MUNICH, "values": {"v_nom": 220}}])
    show("new_network")
    expect(page.get_by_role("banner")).to_contain_text("New network")
    expect(map_view(page)).to_be_visible()  # It is empty, so a click can place a bus.
    show("create_components", components=[{"type": "Bus", "name": "Nowhere"}])
    expect(schematic(page).get_by_text("Nowhere", exact=True)).to_be_visible()
    eventually(page, lambda: server.session.view.get("panel"), "schematic")
    new = server.session.document.id

    # To open its tab is no choice, so the other network still has the map.
    page.get_by_role("tab", name="Components").click()
    page.get_by_role("tab", name="Overview").click()
    expect(schematic(page)).to_be_visible()
    show("show_cases", networks=[cities])
    expect(map_view(page)).to_be_visible()
    show("show_cases", networks=[new])
    expect(schematic(page)).to_be_visible()

    # It does not change while one edits it.
    placed = {"type": "Bus", "name": "Nowhere", "values": {"x": 9, "y": 50}}
    show("update_components", components=[placed])
    page.wait_for_timeout(500)
    expect(schematic(page)).to_be_visible()

    # A map that is chosen stays, too. To go back to the usual drawing is no choice.
    draw_as(page, "Map")
    show("update_components", components=[{**placed, "values": {"x": 10}}])
    page.wait_for_timeout(500)
    expect(map_view(page)).to_be_visible()
    draw_as(page, "Schematic")

    # A choice stays in each network.
    show("show_cases", networks=[cities])
    expect(map_view(page)).to_be_visible()
    draw_as(page, "Schematic")
    show("show_cases", networks=[new])
    show("show_cases", networks=[cities])
    expect(page.get_by_role("banner")).to_contain_text("Six German cities")
    page.wait_for_timeout(500)
    expect(schematic(page)).to_be_visible()


def test_an_edit_of_a_copy_does_not_change_the_drawing(server: Any, page: Page) -> None:
    session = server.session
    do = partial(registry.call, session, actor="human")
    n = pypsa.Network(name="Nowhere")
    n.add("Bus", ["a", "b"])
    n.add("Line", "a-b", bus0="a", bus1="b", x=1)
    with session.lock:
        session.add_network(n, None)
    session.publish()
    # A page that has just been opened has no choice of a drawing yet.
    page.reload()
    drawn = lambda name: expect(switch(page, name)).to_have_attribute(  # noqa: E731
        "aria-pressed", "true"
    )
    drawn("Schematic")
    places = [
        {"type": "Bus", "name": "a", "values": {"x": 10, "y": 50}},
        {"type": "Bus", "name": "b", "values": {"x": 11, "y": 51}},
    ]
    do("update_components", {"components": places})
    drawn("Schematic")
    do("duplicate_network", {"name": "Copy"})
    drawn("Map")
    edit = {"type": "Line", "name": "a-b", "values": {"s_nom": 5}}
    do("update_components", {"components": [edit]})
    page.wait_for_timeout(500)
    drawn("Map")


def test_a_proposal_without_coordinates_is_seen(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    page.reload()
    expect(map_view(page)).to_be_visible()
    show("new_network")
    expect(page.get_by_role("banner")).to_contain_text("New network")
    server.session.preview = True
    bar = page.get_by_role("region", name="Proposed changes")
    nowhere = {"type": "Bus", "name": "Nowhere"}
    for answer, drawing in (("Discard", map_view), ("Apply", schematic)):
        show("create_components", components=[nowhere])
        expect(schematic(page).get_by_text("Nowhere", exact=True)).to_be_visible()
        bar.get_by_role("button", name=answer).click()
        expect(bar).to_be_hidden()
        if answer == "Apply":  # The list on the left has only what is real.
            expect(listed(page, "Bus", "Nowhere")).to_be_visible()
        expect(drawing(page)).to_be_visible()

    # An empty network has the map again.
    page.get_by_role("button", name="Undo").click()
    expect(map_view(page)).to_be_visible()


def test_inputs_and_results_are_apart(server: Any, page: Page) -> None:
    results = page.get_by_role("tab", name="Output")
    legend = page.get_by_text("Highest loading")
    draw_as(page, "Map")
    page.get_by_role("button", name="Optimize", exact=True).click()
    # A run does not take the user away, but says that there is something new.
    expect(results.get_by_role("img", name="new")).to_be_visible(timeout=60_000)
    expect(page.get_by_role("tab", name="Input")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(map_view(page)).to_be_visible()
    expect(legend).to_have_count(0)
    expect(page.get_by_role("slider", name="Snapshot")).to_have_count(0)

    results.click()
    expect(results.get_by_role("img", name="new")).to_have_count(0)
    expect(legend).to_be_visible()
    # It draws the network like the last view of the network, or as the user likes.
    expect(page.get_by_role("region", name="Map").first).to_be_visible()
    draw_as(page, "Schematic")
    expect(schematic(page)).to_be_visible()

    # An edit makes the results outdated, which is said once.
    schematic(page).get_by_role("button", name="Berlin lignite").click()
    page.get_by_role("button", name="Edit the selection").click()
    page.get_by_label("p_nom of Berlin lignite", exact=True).fill("2000")
    page.keyboard.press("Enter")
    expect(results).to_contain_text("outdated")

    # Each group remembers its view, and both draw the network in the same way.
    page.get_by_role("tab", name="Overview").click()
    expect(schematic(page)).to_be_visible()
    page.get_by_role("tab", name="Components").click()
    results.click()
    expect(page.get_by_role("img", name="Supply and demand")).to_be_visible()
    # New components belong to the input.
    add(page, "Line")
    expect(page.get_by_role("tab", name="Overview")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(schematic(page)).to_be_visible()


def test_the_overview_of_the_inputs(server: Any, page: Page) -> None:
    overview = page.get_by_role("region", name="Overview of the inputs")
    expect(overview.get_by_text("Whole network")).to_be_visible()
    capacity = overview.locator("div").filter(
        has=page.get_by_text("Generators", exact=True)
    )
    expect(capacity.last).to_contain_text("21.0 GW")
    technologies = overview.get_by_role("table", name="Technologies")
    expect(technologies.get_by_role("row", name="lignite")).to_contain_text("5,500 MW")

    # It follows the selection and each edit, also those of the agent.
    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(overview.get_by_text("Munich", exact=True)).to_be_visible()
    expect(technologies.get_by_role("row", name="lignite")).to_have_count(0)
    gas = {"type": "Generator", "name": "Munich gas"}
    larger = gas | {"values": {"p_nom": 1234}}
    in_thread(use_tool, server, "update_components", components=[larger])
    row = technologies.get_by_role("row", name="gas")
    expect(row).to_contain_text("1,234 MW")
    # Only what is in the selection.
    row.get_by_role("button").click()
    eventually(page, lambda: server.session.selection, [gas])
    overview.get_by_role("button", name="Show the whole network").click()
    eventually(page, lambda: server.session.selection, [])

    # A carrier stands for all that has it.
    carrier = {"type": "Carrier", "name": "lignite"}
    in_thread(use_tool, server, "select", components=[carrier])
    expect(technologies.get_by_role("row", name="wind")).to_have_count(0)
    technologies.get_by_role("row", name="lignite").get_by_role("button").click()
    plants = [
        {"type": "Generator", "name": f"{city} lignite"}
        for city in ("Berlin", "Cologne")
    ]
    eventually(page, lambda: server.session.selection, plants)
    overview.get_by_role("button", name="Show the whole network").click()
    eventually(page, lambda: server.session.selection, [])

    overview.get_by_role("button", name="8 lines", exact=True).click()
    expect(page.get_by_role("tab", name="Components")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(page.get_by_label("Component type")).to_have_value("Line")


def test_views_remember_what_the_user_did(server: Any, page: Page) -> None:
    results = page.get_by_role("tab", name="Output")
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(results.get_by_role("img", name="new")).to_be_visible(timeout=60_000)

    # A bus stays where the user puts it, also in the drawing of the results.
    # In a small view, a card has only its name.
    card = schematic(page).get_by_role("group").filter(has_text=re.compile("^Hamburg"))
    page.wait_for_timeout(500)
    before = card.evaluate("e => e.style.transform")
    box = card.bounding_box()
    assert box
    page.mouse.move(box["x"] + 20, box["y"] + 8)
    page.mouse.down()
    page.mouse.move(box["x"] - 80, box["y"] + 30, steps=5)
    page.mouse.up()
    placed = card.evaluate("e => e.style.transform")
    assert placed != before
    results.click()
    page.get_by_role("button", name="By component").click()
    expect(card).to_have_attribute("style", re.compile(re.escape(placed)))

    # Both parts stay usable beside an open panel, with a scroll bar if needed.
    page.get_by_role("tab", name="Log", exact=True).click()
    page.get_by_role("button", name="Larger").click()
    drawing = schematic(page).bounding_box()
    assert drawing and drawing["height"] >= 180
    page.get_by_role("slider", name="Snapshot").fill("5")
    page.get_by_role("button", name="Play").click(timeout=5000)
    page.get_by_role("button", name="Pause").click()

    page.get_by_role("tab", name="Statistics").click()
    page.get_by_role("tab", name="Overview").click()
    expect(page.get_by_role("button", name="By component")).to_have_attribute(
        "aria-pressed", "true"
    )
    page.get_by_role("tab", name="Input").click()
    expect(card).to_have_attribute("style", re.compile(re.escape(placed)))

    # Each new component is drawn in the network, not only the first one.
    network = page.get_by_role("tab", name="Input")
    for name in ["Line", "Link"]:
        results.click()
        add(page, name)
        expect(network).to_have_attribute("aria-selected", "true")
    page.keyboard.press("Escape")

    # What is newer than the results has none, which is no error.
    bus = {"type": "Bus", "name": "Kiel"}
    in_thread(use_tool, server, "create_components", components=[bus])
    in_thread(use_tool, server, "select", components=[bus])
    in_thread(use_tool, server, "show_overview", explained=True)
    expect(page.get_by_text("Kiel is not part of these results").first).to_be_visible()
    expect(page.get_by_role("alert")).to_have_count(0)

    # Another network has no new results.
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(page.locator(".run.running")).to_have_count(0, timeout=60_000)
    registry.call(server.session, "new_network", {}, "human")
    for pending in list(server.session.pending):
        registry.resolve(server.session, pending, True)
    expect(explorer(page).get_by_role("region", name="Bus")).to_have_count(0)
    expect(results.get_by_role("img", name="new")).to_have_count(0)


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


def test_a_failed_run_opens_the_solver_log(server: Any, page: Page) -> None:
    plants = list(server.session.network.generators.index)
    change = [{"type": "Generator", "name": n, "values": {"p_nom": 0}} for n in plants]
    in_thread(use_tool, server, "update_components", components=change)
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(page.locator(".run.failed")).to_be_visible(timeout=60_000)
    expect(page.get_by_role("tab", name="Solver")).to_have_attribute(
        "aria-selected", "true"
    )


def test_the_time_slider_moves_the_dispatch(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Output").click()
    expect(page.get_by_role("slider", name="Snapshot")).to_have_count(0)
    page.get_by_role("banner").get_by_role(
        "button", name="Optimize", exact=True
    ).click()
    slider = page.get_by_role("slider", name="Snapshot")
    expect(slider).to_have_attribute("aria-valuetext", "Whole period", timeout=60_000)
    # Lines get their direction from the flow, so they have none before.
    line = schematic(page).get_by_role("group", name="Line Berlin-Munich")
    ends = line.locator("[marker-start], [marker-end]")
    expect(ends).to_have_count(0)

    slider.fill("14")
    expect(slider).to_have_attribute("aria-valuetext", re.compile("14:00"))
    expect(ends).to_have_count(1)
    chart = page.get_by_role("img", name="Supply and demand")
    box = chart.bounding_box()
    assert box
    chart.click(position={"x": box["width"] - 14, "y": 40})
    expect(slider).to_have_value("23")

    # From the last snapshot it starts again at the first one.
    page.get_by_role("button", name="Play").click()
    expect(slider).to_have_value(re.compile(r"^[1-9]$"))
    page.get_by_role("button", name="Pause").click()
    page.get_by_role("button", name="Show whole period").click()
    expect(ends).to_have_count(0)


def test_what_changes_between_two_scenarios(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "set_scenarios", weights={"calm": 0.5, "wind": 0.5})
    more = {
        "type": "Generator",
        "name": "Hamburg wind",
        "values": {"p_nom": 9000},
    }
    in_thread(use_tool, server, "update_components", components=[more], scenario="wind")
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    page.get_by_role("button", name="What changes?").click()
    panel = page.locator(".between-cases")
    # It explains both cases, which takes a while on a busy computer.
    expect(panel).to_contain_text(
        "p_nom of Hamburg wind rises from 6,000 to 9,000", timeout=60_000
    )
    expect(panel).to_contain_text("The total cost falls")

    # The drawing above has the colours of the change, and any other view its own.
    expect(panel.get_by_label("Colour the network")).to_be_checked()
    legend = page.locator(".legend")
    expect(legend).to_contain_text("calm → wind", timeout=60_000)
    # The network keeps clear of the legend, which is higher than that of the results.
    bars = schematic(page).locator(".busbar")

    def is_clear() -> bool:
        tops = [box["y"] for bar in bars.all() if (box := bar.bounding_box())]
        return min(tops) > legend.evaluate("e => e.getBoundingClientRect().bottom")

    eventually(page, is_clear, True)
    expect(
        schematic(page).locator('.busbar[title^="mean price"]').first
    ).to_be_visible()
    shown = server.session.document.id
    told = {"network": shown, "scenario": "calm", "period": None}
    eventually(page, lambda: server.session.view.get("changes", {}).get("before"), told)
    page.get_by_role("tab", name="Overview").click()
    expect(legend).to_contain_text("Highest loading")
    page.get_by_role("tab", name="Changes").click()
    expect(legend).to_contain_text("calm → wind", timeout=60_000)

    # The agent turns them round, removes the colours and brings them back.
    wind = {"scenario": "wind"}
    in_thread(use_tool, server, "show_changes", before=wind, after=told)
    expect(legend).to_contain_text("wind → calm", timeout=60_000)
    in_thread(use_tool, server, "show_changes", draw=False)
    expect(legend).to_contain_text("Highest loading")
    page.get_by_role("tab", name="Overview").click()
    in_thread(use_tool, server, "show_changes")
    expect(legend).to_contain_text("calm → wind", timeout=60_000)
    legend.get_by_role("button", name="Show the results again").click()
    expect(legend).to_contain_text("Highest loading")

    panel.get_by_role("button", name="Swap").click()
    expect(panel).to_contain_text("p_nom of Hamburg wind falls from 9,000 to 6,000")
    panel.get_by_role("button", name="Hamburg wind").first.click()
    chosen = {"type": "Generator", "name": "Hamburg wind"}
    eventually(page, lambda: server.session.selection, [chosen])
    panel.get_by_role("button", name="Ask the agent").click()
    chat = page.get_by_role("log", name="Conversation")
    question = "What changes from wind to calm, and why?"
    expect(chat.get_by_text(question).first).to_be_visible()

    # A network that is opened meanwhile can be chosen as well.
    page.get_by_role("tab", name="Overview").click()
    in_thread(use_tool, server, "duplicate_network", name="Other")
    page.get_by_role("tab", name="Changes").click()
    options = panel.get_by_label("From", exact=True).locator("option")
    expect(options).to_have_count(4, timeout=60_000)


def test_what_changes_between_two_networks(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    base = server.session.document
    show("duplicate_network", name="More wind")
    wind = {"type": "Generator", "name": "Hamburg wind"}
    solar = {"type": "Generator", "name": "Munich solar"}
    more = {**wind, "values": {"p_nom": 9000}}
    show("update_components", components=[more])
    # As an action, so that the page knows.
    show("delete_components", components=[solar])
    page.get_by_role("button", name="Confirm").click()
    expect(page.get_by_role("dialog", name="Confirmation")).to_have_count(0)
    show("optimize")
    show("get_state", wait=50)

    page.get_by_role("button", name="What changes?").click()
    panel = page.locator(".between-cases")
    # It explains both cases, which takes a while on a busy computer.
    expect(panel).to_contain_text(
        "p_nom of Hamburg wind rises from 6,000 to 9,000", timeout=60_000
    )
    expect(panel).to_contain_text("Munich solar is gone")
    expect(panel.get_by_label("Colour the network")).to_be_checked()
    legend = page.locator(".legend")
    arrow = f"{base.name} → More wind"
    expect(legend).to_contain_text(arrow, timeout=60_000)
    # What the shown network does not have cannot be selected.
    expect(panel.get_by_role("button", name="Hamburg wind").first).to_be_visible()
    expect(panel.get_by_role("button", name="Munich solar")).to_have_count(0)

    # A choice stays while the user looks at the other network.
    panel.get_by_role("button", name="Swap").click()
    expect(legend).to_contain_text(f"More wind → {base.name}", timeout=60_000)
    show("show_cases", networks=[base.id])
    expect(page.get_by_role("banner")).to_contain_text(base.name)
    expect(legend).to_contain_text(f"More wind → {base.name}", timeout=60_000)
    expect(panel.get_by_role("button", name="Munich solar").first).to_be_visible()

    # One without results has no legend, and so no colours of the change either.
    in_thread(
        registry.call, server.session, "new_network", {"template": "example"}, "human"
    )
    third = server.session.document
    expect(legend).to_have_count(0)
    expect(schematic(page).get_by_text("Munich", exact=True)).to_be_visible()
    expect(schematic(page).locator('.busbar[title^="mean price"]')).to_have_count(0)
    show("show_cases", networks=[base.id])
    expect(legend).to_contain_text(f"More wind → {base.name}", timeout=60_000)
    in_thread(server.session.close_network, third)

    # Without a second network there is nothing left to compare.
    other = next(d.id for d in server.session.documents if d is not base)
    in_thread(server.session.close_network, server.session.require_network(other))
    show("select", components=[wind])
    expect(legend).to_contain_text("Highest loading")
    expect(panel).to_have_count(0)


def test_explain_what_drives_a_result(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    page.get_by_role("tab", name="Output").click()
    chart = page.get_by_role("img", name="Price, per MWh")
    chart.click(position={"x": 60, "y": 20})
    page.get_by_role("button", name="Explain", exact=True).click()
    panel = page.locator(".explain")
    expect(panel).to_contain_text("06-01 00:00")
    expect(panel).to_contain_text("What drives the results")

    # It follows what the user selects and the time.
    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(panel).to_contain_text("Price in Munich")
    page.get_by_role("slider", name="Snapshot").fill("16")
    expect(panel).to_contain_text("06-01 16:00")

    # The parts add up to the price that the overview shows.
    row = panel.get_by_role("row", name="Berlin lignite")
    expect(row).to_contain_text("45.00")

    # A name leads to the component, and Back returns.
    row.get_by_role("button", name="Berlin lignite").click()
    lignite = {"type": "Generator", "name": "Berlin lignite"}
    eventually(page, lambda: server.session.selection, [lignite])
    expect(panel).to_contain_text("What drives Berlin lignite")
    panel.get_by_role("button", name="Back", exact=True).click()
    eventually(page, lambda: server.session.selection, [MUNICH])

    # The agent gets the question, and what it is about stays beside the answer.
    question = "What drives the price of Munich at 06-01 16:00?"
    panel.get_by_role("button", name="Ask the agent").click()
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text("Selected in the GUI: ")
    expect(chat.get_by_text(question).first).to_be_visible()
    expect(panel).to_contain_text("Price in Munich")

    # The agent opens and folds it, and knows if it is there.
    told = lambda: server.session.view["overview"]["explained"]  # noqa: E731
    in_thread(use_tool, server, "show_overview", explained=False)
    expect(panel).to_have_count(0)
    eventually(page, told, False)
    in_thread(use_tool, server, "show_overview", explained=True, snapshot=16)
    expect(panel).to_contain_text("Price in Munich")
    eventually(page, told, True)


def test_the_menu_of_a_component(server: Any, page: Page) -> None:
    chosen = lambda: sorted(ref["name"] for ref in server.session.selection)  # noqa: E731
    menu = page.get_by_role("dialog", name="Selection", exact=True)
    lignite = schematic(page).get_by_role("button", name="Cologne lignite")

    # A right-click selects it first. Escape closes the menu before it clears.
    lignite.click(button="right")
    expect(menu.get_by_role("heading").first).to_have_text("Generator Cologne lignite")
    expect(menu.get_by_role("button", name="Explain")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    assert chosen() == ["Cologne lignite"]

    # To its row in the table, also if a filter hides that.
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Filter").fill("wind")
    page.get_by_role("tab", name="Overview").click()
    lignite.click(button="right")
    menu.get_by_role("button", name="Edit in the table").click()
    cell = page.get_by_label("p_nom of Cologne lignite", exact=True)
    expect(cell).to_be_focused()
    expect(menu).to_have_count(0)
    # A value for each time can start from any cell.
    marginal = page.get_by_label("marginal_cost of Cologne lignite", exact=True)
    marginal.hover()
    page.get_by_role("button", name="Cologne lignite: marginal_cost over time").click()
    dialog = page.get_by_role("dialog", name="Time series")
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    page.get_by_label("Add a column").select_option("*")
    expect(page.get_by_role("columnheader", name="ramp_limit_up")).to_have_count(1)

    # The list on the left, a branch, and several at once.
    item = listed(page, "Generator", "Munich gas")
    item.click(button="right")
    menu.get_by_role("button", name="Same carrier 2").click()
    eventually(page, chosen, ["Frankfurt gas", "Munich gas"])
    item.click(button="right")
    expect(menu.get_by_role("list", name="Selected items")).to_contain_text(
        "Munich gas"
    )
    assert chosen() == ["Frankfurt gas", "Munich gas"]
    menu.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog", name="Confirmation").get_by_role(
        "button", name="Confirm"
    ).click()
    expect(item).to_have_count(0)
    page.get_by_role("tab", name="Overview").click()
    line = schematic(page).get_by_role("group", name="Line Berlin-Munich")
    box = line.locator(".react-flow__edge-path").bounding_box()
    assert box
    middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.click(*middle, button="right")
    expect(menu.get_by_role("heading").first).to_have_text("Line Berlin-Munich")
    page.keyboard.press("Escape")

    # The map has the same.
    draw_as(page, "Map")
    page.wait_for_timeout(1000)
    in_thread(use_tool, server, "look_at", components=[MUNICH])
    page.wait_for_timeout(500)
    area = map_view(page).bounding_box()
    assert area
    page.mouse.click(
        area["x"] + area["width"] / 2, area["y"] + area["height"] / 2, button="right"
    )
    expect(menu.get_by_role("heading").first).to_have_text("Bus Munich")


def test_edit_finds_a_row_far_down(server: Any, page: Page) -> None:
    large_network().export_to_netcdf(server.session.workspace / "large.nc")
    in_thread(use_tool, server, "load_network", path="large.nc")
    expect(page.get_by_role("banner")).to_contain_text("Grid of 400")
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Bus")
    # The filter finds some rows, but not that one.
    page.get_by_label("Filter").fill("bus 1")
    for name in ("bus 250", "bus 399"):
        in_thread(
            use_tool, server, "select", components=[{"type": "Bus", "name": name}]
        )
        page.keyboard.press("Control+1")
        expect(title(page)).to_have_text(name)
        page.keyboard.press("Control+e")
        cell = page.locator(".grid-box input:focus")
        expect(cell).to_have_attribute("aria-label", re.compile(f"of {name}$"))
        expect(cell).to_be_in_viewport()
    # The button deletes only what the filter shows.
    delete = page.get_by_role("button", name="Delete the selected 1")
    expect(delete).to_be_visible()
    page.get_by_label("Filter").fill("bus 1")
    expect(delete).to_have_count(0)


def test_the_menu_opens_only_at_once(server: Any, page: Page) -> None:
    menu = page.get_by_role("dialog", name="Selection", exact=True)
    selected = partial(in_thread, use_tool, server, "select")
    lignite = listed(page, "Generator", "Berlin lignite")
    lignite.click(button="right")
    expect(menu).to_be_visible()
    # Something else is selected, and later the first one again.
    selected(components=[MUNICH])
    expect(menu).to_have_count(0)
    selected(components=[{"type": "Generator", "name": "Berlin lignite"}])
    expect(lignite).to_have_attribute("aria-pressed", "true")
    page.wait_for_timeout(300)
    expect(menu).to_have_count(0)

    # What is only proposed has no menu, also not once it is real.
    server.session.preview = True
    values = {"bus": "Berlin"}
    gas = {"type": "Generator", "name": "Berlin gas", "values": values}
    in_thread(use_tool, server, "create_components", components=[gas])
    asset = schematic(page).get_by_role("button", name="Berlin gas")
    asset.click(button="right")
    bar = page.get_by_role("region", name="Proposed changes")
    bar.get_by_role("button", name="Apply").click()
    expect(listed(page, "Generator", "Berlin gas")).to_be_visible()
    asset.click()
    expect(title(page)).to_have_text("Berlin gas")
    page.wait_for_timeout(300)
    expect(menu).to_have_count(0)

    # With keys, it opens at its button, and Escape returns there.
    more = page.get_by_role("button", name="More for the selection")
    more.focus()
    page.keyboard.press("Enter")
    expect(menu).to_be_visible()
    button, box = more.bounding_box(), menu.bounding_box()
    assert button and box and abs(box["x"] - button["x"]) < 2
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    expect(more).to_be_focused()


def test_the_agent_has_the_right_side(server: Any, page: Page) -> None:
    side = page.get_by_role("region", name="Agent", exact=True)
    message = side.get_by_label("Message to the agent")
    place = message.bounding_box()
    listed(page, "Generator", "Cologne lignite").click()
    expect(title(page)).to_have_text("Cologne lignite")
    assert place and place == message.bounding_box()
    expect(side.get_by_role("tab")).to_have_count(0)

    # A form for something new is beside the network, and does not cover it.
    munich = schematic(page).get_by_text("Munich", exact=True)
    add(page, "Generator")
    form = new(page, "Generator")
    munich.click()
    expect(form.get_by_label("bus", exact=True)).to_have_value("Munich")
    left, area = form.bounding_box(), schematic(page).bounding_box()
    assert left and area and area["x"] + area["width"] <= left["x"] + 1
    page.keyboard.press("Escape")
    expect(form).to_have_count(0)

    # In the smallest window of the desktop app, the form is below the network.
    page.set_viewport_size({"width": 900, "height": 600})
    add(page, "Line")
    form = new(page, "Line")
    below, area = form.bounding_box(), schematic(page).bounding_box()
    assert below and area
    assert area["width"] > 300 and below["y"] - area["y"] > 120
    expect(form.get_by_role("button", name="Create")).to_be_in_viewport()
    page.keyboard.press("Escape")

    # In a low window, nothing overlaps.
    page.set_viewport_size({"width": 1300, "height": 700})
    settings = page.get_by_role("button", name="Voice settings")
    settings.click()
    preview = page.get_by_label("Preview changes first").bounding_box()
    voice = page.get_by_role("region", name="Voice").bounding_box()
    assert preview and voice and preview["y"] + preview["height"] <= voice["y"]
    settings.click(timeout=5000)


def test_a_report_by_hand_and_by_the_agent(
    server: Any, page: Page, tmp_path: Any
) -> None:
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "open_panel", panel="report")
    page.get_by_role("button", name="Start with a summary").click()
    report = page.get_by_role("region", name="Report", exact=True)
    block = partial(report.get_by_role, "region")
    expect(block(name="Setup")).to_contain_text("7 buses and 8 lines")
    expect(block(name="Results at a glance")).to_contain_text("Total cost")
    expect(block(name="The highest price")).to_contain_text("sets the price")
    expect(block(name="Costs").get_by_role("button", name="wind")).to_be_visible()

    # Text, by the user and then by the agent.
    tools = page.get_by_role("toolbar", name="Report")
    tools.get_by_role("button", name="Text").click()
    report.get_by_label("Title", exact=True).fill("Answer")
    report.get_by_label("Text", exact=True).fill("The price is **41**.")
    report.get_by_role("button", name="Save", exact=True).click()
    answer = block(name="Answer")
    expect(answer.locator("strong")).to_have_text("41")
    id_ = server.session.notes["report"]["blocks"][-1]["id"]
    change = [{"id": id_, "text": "The price is **42**. ![x](https://a.b/c.png)"}]
    in_thread(use_tool, server, "edit_report", change=change)
    expect(answer.locator("strong")).to_have_text("42")
    expect(answer.locator("img")).to_have_count(0)
    answer.hover()
    answer.get_by_role("button", name="Move up").click()
    names = report.locator(".report-block")
    expect(names.nth(-2)).to_have_attribute("aria-label", "Answer")
    names.last.hover()
    names.last.get_by_role("button", name="Remove").click()
    expect(names.last).to_have_attribute("aria-label", "Answer")
    tools.get_by_role("button", name="Undo in the report").click()
    expect(names.last).to_have_attribute("aria-label", "The highest price")

    # A click on a time leads to what drives it.
    chart = block(name="Supply and demand over time").get_by_role("img")
    chart.click(position={"x": 52, "y": 60})
    expect(page.locator(".explain").last).to_contain_text("06-01 00:00")
    expect(page.get_by_role("tab", name="Overview")).to_have_attribute(
        "aria-selected", "true"
    )
    in_thread(use_tool, server, "open_panel", panel="report")

    # The file stands alone.
    with page.expect_download() as download:
        in_thread(use_tool, server, "export_report", format="html")
    file = tmp_path / "report.html"
    download.value.save_as(file)
    html = file.read_text()
    assert "http://127.0.0.1" not in html
    assert "<button" not in html
    assert "<script" not in html
    assert page.context.browser
    alone = page.context.browser.new_page()
    alone.goto(file.as_uri())
    expect(alone.get_by_role("heading", name="Answer")).to_be_visible()
    expect(alone.get_by_role("img", name="Energy balance over time")).to_be_visible()
    alone.close()

    # What the statistics show can go into it, too.
    in_thread(use_tool, server, "show_statistics", metric="price", chart="duration")
    statistics = page.get_by_role("region", name="Statistics", exact=True)
    statistics.get_by_role("button", name="Add to report").click()
    statistics.get_by_role("button", name="Added. Open the report").click()
    expect(block(name="Price", exact=True)).to_be_visible()


def test_what_is_typed_in_the_report_stays(
    server: Any, page: Page, tmp_path: Any
) -> None:
    # There is a report before the first run, too.
    in_thread(use_tool, server, "start_report", template="empty")
    text = {"kind": "text", "title": "Old", "text": "Old text"}
    in_thread(use_tool, server, "edit_report", add=[text])
    in_thread(use_tool, server, "open_panel", panel="report")
    report = page.get_by_role("region", name="Report", exact=True)
    old = report.get_by_role("region", name="Old")
    old.hover()
    old.get_by_role("button", name="Edit").click()
    title = report.get_by_label("Title", exact=True)
    title.fill("Mine")

    # The agent changes the same block, and the human looks elsewhere.
    id_ = server.session.notes["report"]["blocks"][0]["id"]
    change = [{"id": id_, "text": "New text"}]
    in_thread(use_tool, server, "edit_report", change=change)
    page.get_by_role("tab", name="Input", exact=True).click()
    page.get_by_role("tab", name="Output", exact=True).click()
    expect(title).to_have_value("Mine")

    # A file has the last change, and not the form.
    add = [{"kind": "text", "title": "Last", "text": "The end"}]
    in_thread(use_tool, server, "edit_report", add=add)
    with page.expect_download() as download:
        in_thread(use_tool, server, "export_report", format="html")
    file = tmp_path / "report.html"
    download.value.save_as(file)
    html = file.read_text()
    assert "The end" in html
    assert "New text" in html
    assert "<form" not in html

    report.get_by_role("button", name="Save", exact=True).click()
    mine = report.get_by_role("region", name="Mine")
    expect(mine).to_contain_text("New text")
    expect(title).to_have_count(0)

    # What the agent removes meanwhile is saved as a new block.
    mine.hover()
    mine.get_by_role("button", name="Edit").click()
    report.get_by_label("Text", exact=True).fill("Kept")
    in_thread(use_tool, server, "edit_report", remove=[id_])
    expect(mine).to_have_count(0)
    report.get_by_role("button", name="Save", exact=True).click()
    expect(mine).to_contain_text("Kept")


def test_another_network_shows_its_own_results(server: Any, page: Page) -> None:
    heat = pypsa.Network(snapshots=["now"])
    heat.add("Bus", ["power", "warmth"], carrier=["AC", "heat"])
    heat.add(
        "Generator", "boiler", bus="warmth", carrier="boiler", p_nom=9, marginal_cost=1
    )
    heat.add("Load", ["town", "homes"], bus=["power", "warmth"], p_set=[5, 4])
    heat.add("Generator", "gas", bus="power", carrier="gas", p_nom=9, marginal_cost=1)
    power = pypsa.Network(snapshots=range(6))
    power.add("Bus", "power", carrier="AC")
    power.add("Load", "town", bus="power", p_set=5)
    power.add(
        "Generator",
        "coal",
        bus="power",
        carrier="coal",
        p_nom=9,
        marginal_cost=1,
        committable=True,
    )
    for name, n in {"heat": heat, "power": power}.items():
        n.optimize(solver_name="highs")
        n.export_to_netcdf(server.session.workspace / f"{name}.nc")

    in_thread(use_tool, server, "load_network", path="heat.nc")
    page.get_by_role("tab", name="Output").click()
    # The chart has the main energy carrier, and says how to see another one.
    overview = page.locator(".overview")
    only = overview.get_by_text("Shows only AC. To see heat, select it")
    expect(only).to_be_visible()
    expect(overview.get_by_role("cell", name="boiler")).to_have_count(0)
    tree = explorer(page).get_by_role("region", name="Energy carrier")
    tree.get_by_role("button", name="heat", exact=True).click()
    expect(overview.get_by_role("cell", name="boiler")).to_be_visible()
    expect(only).to_have_count(0)
    # Of a selection, only the statistics have all of it.
    in_thread(
        use_tool,
        server,
        "select",
        components=[{"type": "Bus", "name": name} for name in ("power", "warmth")],
    )
    expect(overview.get_by_text("Shows only AC. Statistics has heat")).to_be_visible()
    # With one snapshot there is no time to choose, but the area is visible.
    expect(page.get_by_role("slider", name="Snapshot")).to_have_count(0)
    area = page.get_by_role("img", name="Supply and demand").locator(".area")
    box = area.bounding_box()
    assert box and box["width"] > 100

    in_thread(use_tool, server, "load_network", path="power.nc")
    expect(page.get_by_role("cell", name="coal")).to_be_visible()
    expect(page.get_by_text("A run finds no prices")).to_be_visible()
    expect(page.get_by_role("cell", name="boiler")).to_have_count(0)
    expect(page.get_by_role("group", name="Time span")).to_have_count(0)
    page.get_by_role("button", name="By technology").click()
    expect(page.get_by_text("with whole units")).to_be_visible()
    expect(page.get_by_role("row", name="coal Generator")).to_be_visible()


def test_the_statistics_answer_with_charts(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Optimize", exact=True).click()
    page.get_by_role("tab", name="Output").click()
    page.get_by_role("tab", name="Statistics").click()
    area = page.get_by_role("region", name="Statistics")
    kind = area.get_by_label("Chart", exact=True)
    # The energy balance has a bar for each energy carrier, with all technologies.
    balance = area.get_by_role("figure", name="Energy balance")
    expect(balance.get_by_role("button")).to_have_count(2, timeout=60_000)
    key = area.get_by_role("table")
    expect(key).to_contain_text("Withdrawal")
    expect(key.get_by_role("row", name="wind")).to_be_visible()
    group, split = area.get_by_label("Group by"), area.get_by_label("Split by")
    expect(group).to_have_value("bus_carrier")
    expect(split).to_have_value("carrier")

    # What the balance splits by itself is no choice for other statistics.
    group.select_option("bus")
    expect(split).to_have_value("carrier")
    area.get_by_role("button", name="Capacity", exact=True).click()
    expect(split).to_have_value("")
    area.get_by_role("button", name="Energy balance").click()
    group.select_option("bus_carrier")
    split.select_option("carrier")

    split.select_option("")
    expect(key).to_have_count(0)
    expect(split).to_have_value("")
    split.select_option("carrier")
    expect(key).to_be_visible()

    # What is stored and used again cancels out in the net balance only.
    group.select_option("carrier")
    both = balance.locator(".bars-row").filter(has_text="battery").locator(".piece")
    expect(both).to_have_count(2)
    kind.select_option("Table")
    expect(area.get_by_role("columnheader")).to_have_text(
        [re.compile("Wh"), "Supply", "Withdrawal", "Net"]
    )
    kind.select_option("Bars")
    area.get_by_role("button", name="Net balance").click()
    bars = area.get_by_role("figure", name="Net balance")
    expect(bars.get_by_role("button")).to_have_count(6)

    # A click on a bar selects what is behind it, and the chart can stay with that.
    bars.get_by_role("button", name="lignite").locator(".bars-name").click()
    eventually(page, lambda: len(server.session.selection), 2)
    area.get_by_role("button", name="Only the selection").click()
    expect(bars.get_by_role("button")).to_have_count(1)
    area.get_by_role("button", name="Show the whole network").click()
    expect(bars.get_by_role("button")).to_have_count(6)

    area.get_by_role("button", name="Energy balance").click()
    kind.select_option("Over time")
    chart = area.get_by_role("img", name="Energy balance over time")
    expect(chart.locator(".area").first).to_be_visible()
    kind.select_option("Duration")
    expect(area.get_by_role("img", name="Energy balance, sorted")).to_be_visible()
    kind.select_option("Day pattern")
    expect(area).to_contain_text("at least two days")

    # Costs have no values over time, so they are shown as bars.
    area.get_by_role("button", name="Total cost").click()
    expect(area.get_by_role("figure", name="Total cost")).to_be_visible()
    expect(kind.get_by_role("option", name="Over time")).to_be_disabled()
    area.get_by_role("button", name="Filter").click()
    area.get_by_role("checkbox", name="lignite").check()
    expect(area.get_by_role("figure").get_by_role("button")).to_have_count(1)
    area.get_by_role("button", name="Show everything").click()
    page.keyboard.press("Escape")

    area.get_by_role("button", name="Capacity", exact=True).click()
    kind.select_option("Table")
    area.get_by_label("Split by").select_option("bus")
    with page.expect_download() as download:
        area.get_by_role("button", name="Save as CSV").click()
    text = download.value.path().read_text()
    assert text.splitlines()[0].endswith('"Capacity, MW"')
    assert len(text.splitlines()) == 6
    kind.select_option("Map")
    # Five cities have power plants, and hydrogen has a bus of its own.
    spots = area.get_by_role("group", name="Capacity on the map").get_by_role("button")
    expect(spots).to_have_count(6)
    area.get_by_role("button", name="Price", exact=True).click()
    # The scale has the colours of the circles.
    ramp = area.locator(".ramp").evaluate("e => getComputedStyle(e).backgroundImage")
    lowest, *_, highest = re.findall(r"rgb\([^)]+\)", ramp)
    circles = area.locator(".pie-map .spot circle:not(.target)")
    fills = circles.evaluate_all("all => all.map(e => getComputedStyle(e).fill)")
    assert {lowest, highest} <= set(fills)


def test_groups_are_selected_together(server: Any, page: Page) -> None:
    listed(page, "Generator", "Cologne lignite").click()
    expect(title(page)).to_have_text("Cologne lignite")
    menu_of(page).get_by_role("button", name="Same carrier 2").click()
    expect(title(page)).to_have_text("Berlin lignite and Cologne lignite")

    for view in ["Schematic", "Map"]:
        draw_as(page, view)
        page.wait_for_timeout(1000)
        area = page.get_by_role("region", name=view).first
        box = area.bounding_box()
        assert box
        page.keyboard.down("Shift")
        page.mouse.move(box["x"] + 5, box["y"] + 5)
        page.mouse.down()
        right, bottom = box["x"] + box["width"], box["y"] + box["height"]
        page.mouse.move(right - 60, bottom - 60, steps=5)
        page.mouse.move(right - 5, bottom - 5, steps=2)
        page.mouse.up()
        page.keyboard.up("Shift")
        eventually(page, lambda: len(server.session.selection), 6)
        listed(page, "Bus", "Berlin").click()
        expect(title(page)).to_have_text("Berlin")


def test_a_line_is_drawn_between_two_buses(server: Any, page: Page) -> None:
    form = new(page, "Line")
    lines = server.session.network.lines

    # One click on each bus.
    add(page, "Line")
    schematic(page).get_by_text("Hamburg", exact=True).click()
    schematic(page).get_by_text("Munich", exact=True).click()
    expect(form.get_by_label("name", exact=True)).to_have_value("Hamburg-Munich")
    form.get_by_label("x Ohm").fill("80")
    form.get_by_role("button", name="Create").click()
    expect(title(page)).to_have_text("Hamburg-Munich")

    # Or by dragging from one to the other. The view settles before that.
    page.wait_for_timeout(1000)
    card = schematic(page).get_by_role("group").filter(has_text="Cologne load")
    card.hover()
    handle = card.locator('[data-handleid="out"]').bounding_box()
    target = schematic(page).get_by_text("Munich", exact=True).bounding_box()
    assert handle and target
    page.mouse.move(handle["x"] + 4, handle["y"] + 4)
    page.mouse.down()
    # It can end anywhere on the card, also far from the middle.
    corner = target["x"] + 6
    page.mouse.move(corner, target["y"] - 30, steps=5)
    page.mouse.move(corner, target["y"] + target["height"] / 2, steps=3)
    page.mouse.up()
    expect(form.get_by_label("bus0")).to_have_value("Cologne")
    expect(form.get_by_label("bus1")).to_have_value("Munich")
    page.keyboard.press("Escape")
    expect(form).to_have_count(0)
    assert len(server.session.network.lines) == len(lines) + 1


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


def test_the_table_edits_like_a_spreadsheet(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Generator")
    table = page.get_by_role("table", name="generators")

    def values(attribute: str) -> dict[str, Any]:
        return dict(server.session.network.generators[attribute])

    cell = table.get_by_label("p_nom of Berlin lignite")
    cell.fill("2222")
    cell.press("Enter")
    expect(table.get_by_label("p_nom of Cologne lignite")).to_be_focused()
    expect(page.get_by_role("button", name="Undo")).to_be_enabled()
    assert values("p_nom")["Berlin lignite"] == 2222

    # A block from a spreadsheet fills cells to the right and down.
    table.get_by_label("p_nom of Frankfurt gas").focus()
    page.evaluate(
        """() => {
            const data = new DataTransfer();
            data.setData("text", "11\\t21\\n12\\t22");
            const paste = { clipboardData: data, bubbles: true, cancelable: true };
            document.activeElement.dispatchEvent(new ClipboardEvent("paste", paste));
        }"""
    )
    expect(table.get_by_label("marginal_cost of Munich gas")).to_have_value("22")
    assert values("p_nom")["Frankfurt gas"] == 11

    # Changes of many are one step to undo.
    listed(page, "Generator", "Frankfurt gas").click()
    listed(page, "Generator", "Munich gas").click(modifiers=["ControlOrMeta"])
    expect(table.locator('.grid-row[data-selected="true"]')).to_have_count(2)
    page.get_by_label("Attribute").select_option("p_nom")
    page.get_by_label("Change", exact=True).select_option("multiply")
    page.get_by_label("Value", exact=True).fill("10")
    page.get_by_role("button", name="Apply", exact=True).click()
    expect(table.get_by_label("p_nom of Munich gas")).to_have_value("120")
    expect(table.get_by_label("p_nom of Berlin lignite")).to_have_value("2222")
    page.get_by_role("columnheader", name="p_nom", exact=False).first.click()
    first = table.get_by_role("row").nth(1)
    expect(first.get_by_label("name of")).to_have_value("Frankfurt gas")

    page.get_by_role("button", name="Undo").focus()
    page.keyboard.press("Control+z")
    expect(table.get_by_label("p_nom of Munich gas")).to_have_value("12")
    page.keyboard.press("Control+Shift+z")
    expect(table.get_by_label("p_nom of Munich gas")).to_have_value("120")

    # What the server refuses goes back to the old value.
    cell = table.get_by_label("bus of Munich gas")
    cell.fill("Atlantis")
    cell.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("Atlantis")
    expect(cell).to_have_value("Munich")


def test_the_table_protects_what_is_there(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Generator")
    table = page.get_by_role("table", name="generators")
    session = server.session

    # Emptying a number means its default, not an unknown number.
    cell = table.get_by_label("p_nom of Berlin lignite")
    cell.fill("")
    cell.press("Enter")
    expect(cell).to_have_value("0")
    expect(page.get_by_role("button", name="Undo")).to_be_enabled()
    assert session.network.generators.p_nom["Berlin lignite"] == 0
    # The cursor is in a cell, but nothing is typed there.
    page.keyboard.press("Control+z")
    expect(cell).to_have_value("2500")

    # A change and a selection by the agent leave alone what the human types.
    cell.fill("12")
    change = {"type": "Generator", "name": "Berlin lignite", "values": {"p_nom": 500}}
    in_thread(use_tool, server, "update_components", components=[change])
    load = {"type": "Load", "name": "Berlin load"}
    in_thread(use_tool, server, "select", components=[load])
    expect(listed(page, "Load", "Berlin load")).to_have_attribute(
        "aria-pressed", "true"
    )
    cell.press_sequentially("3")
    expect(cell).to_have_value("123")
    cell.press("Enter")
    expect(table.get_by_label("p_nom of Cologne lignite")).to_be_focused()
    eventually(page, lambda: session.network.generators.p_nom["Berlin lignite"], 123)

    # The arrows also pass a time series.
    cell = table.get_by_label("p_max_pu of Hamburg wind")
    cell.focus()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    expect(table.get_by_label("p_max_pu of Berlin lignite")).to_be_focused()

    # Fast keys are not lost while the cursor moves.
    table.get_by_label("marginal_cost of Berlin lignite").select_text()
    page.keyboard.type("31\n32\n33\n")
    expect(table.get_by_label("marginal_cost of Frankfurt gas")).to_have_value("33")
    names = ["Berlin lignite", "Cologne lignite", "Frankfurt gas"]

    def costs() -> list[float]:
        return session.network.generators.marginal_cost[names].tolist()

    eventually(page, costs, [31, 32, 33])


def test_time_series_from_a_dialog_and_from_csv(
    server: Any, page: Page, tmp_path: Any
) -> None:
    listed(page, "Generator", "Munich gas").click()
    expect(title(page)).to_have_text("Munich gas")
    page.keyboard.press("Control+e")
    page.get_by_label("p_max_pu of Munich gas", exact=True).focus()
    page.get_by_role("button", name="Munich gas: p_max_pu over time").click()
    dialog = page.get_by_role("dialog", name="Time series")
    expect(dialog.get_by_role("status")).to_contain_text("same value")
    dialog.get_by_label("Values").fill("1 0.5")
    dialog.get_by_role("button", name="Repeat to fill 24").click()
    dialog.get_by_label("Factor").fill("0.5")
    dialog.get_by_role("button", name="Multiply").click()
    expect(dialog.get_by_role("status")).to_contain_text("24 of 24")
    dialog.get_by_role("button", name="Save").click()
    cell = page.get_by_role("button", name="p_max_pu of Munich gas")
    expect(cell).to_have_text("∿ over time")
    series = server.session.network.generators_t.p_max_pu["Munich gas"]
    assert series.tolist() == [0.5, 0.25] * 12

    file = tmp_path / "loads.csv"
    rows = "".join(f"{i},{2 * i}\n" for i in range(24))
    file.write_text("Berlin load,Atlantis\n" + rows)
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Load")
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Import CSV").click()
    chooser.value.set_files(file)
    expect(page.get_by_text("Imported 1 series, row by row.")).to_contain_text(
        "Atlantis"
    )
    loads = server.session.network.loads_t.p_set["Berlin load"]
    assert loads.tolist() == list(range(24))


def test_solver_settings_log_and_cancel(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Optimization settings").click()
    settings = page.get_by_role("region", name="Solver", exact=True)
    settings.get_by_label("Method").select_option("ipm")
    page.get_by_role("tab", name="Solver").click()

    page.get_by_role("button", name="Optimize", exact=True).click()
    page.get_by_role("button", name="Cancel").click()
    status = page.locator(".run")
    expect(status).to_have_text("Optimization cancelled.")

    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(status).to_contain_text("Solved", timeout=60_000)
    expect(page.get_by_label("Solver log")).to_contain_text("IPX")
    page.reload()
    page.get_by_role("button", name="Optimization settings").click()
    expect(settings.get_by_label("Method")).to_have_value("ipm")


def test_terminal_runs_in_the_gui(page: Page) -> None:
    page.get_by_role("tab", name="Terminal").click()
    expect(page.locator(".xterm-rows")).to_contain_text(re.compile(r"[#$]"))
    page.keyboard.type("echo $((6*7))\n")
    expect(page.locator(".xterm-rows")).to_contain_text("42")


def test_the_chat_proposes_changes_and_goes_on(server: Any, page: Page) -> None:
    server.session.preview = True
    field = page.get_by_label("Message to the agent")
    field.fill("Add wind in Bremen")
    field.press("Enter")
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text("Please apply it.")

    bar = page.get_by_role("region", name="Proposed changes")
    expect(bar).to_contain_text("+3 added")
    card = schematic(page).locator(".busbar", has_text="Bremen")
    expect(card).to_have_attribute("data-proposed", "added")
    card.click()  # It is not there yet, so it cannot be selected.
    bar.get_by_role("button", name="Details").click()
    expect(bar.get_by_role("list")).to_contain_text("p_nom 500")
    expect(listed(page, "Bus", "Bremen")).to_have_count(0)
    assert server.session.selection == []

    bar.get_by_role("button", name="Apply").click()
    expect(bar).to_be_hidden()
    expect(card).not_to_have_attribute("data-proposed", "added")
    # The agent optimizes, and opens the chart for the new bus.
    expect(chat.locator("strong", has_text="Overview")).to_be_visible()
    expect(page.get_by_role("tab", name="Overview")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(page.locator(".overview").get_by_text("Bremen", exact=True)).to_be_visible()

    page.reload()
    expect(chat).to_contain_text("Applied. Next: optimize")
    page.get_by_role("button", name="New conversation").click()
    expect(chat).to_contain_text("Ask about the network")


def test_the_chat_clears_the_field_once_a_message_is_sent(page: Page) -> None:
    field = page.get_by_label("Message to the agent")
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text("Ask about the network")
    for message in ("First question", "Second question"):
        field.press_sequentially(message)
        field.press("Enter")
        expect(chat.locator(".answer").last).to_contain_text(message)
        expect(field).to_have_value("", timeout=2_000)
        expect(page.get_by_role("button", name="Send")).to_be_visible()

    field.press_sequentially("Do it slowly")
    page.get_by_role("button", name="Send").click()
    expect(chat).to_contain_text("One moment.")
    expect(field).to_have_value("", timeout=2_000)
    # What you write while the agent works is not sent, and stays.
    field.press_sequentially("Then this")
    field.press("Enter")
    page.get_by_role("button", name="Stop").click()
    expect(page.get_by_role("button", name="Send")).to_be_visible()
    expect(field).to_have_value("Then this")


def test_changes_and_deletions_are_marked(server: Any, page: Page) -> None:
    server.session.preview = True
    load = {"type": "Load", "name": "Berlin load"}
    line = {"type": "Line", "name": "Hamburg-Berlin"}
    in_thread(use_tool, server, "delete_components", components=[load])
    change = line | {"values": {"s_nom": 9}}
    in_thread(use_tool, server, "update_components", components=[change])
    bar = page.get_by_role("region", name="Proposed changes")
    page.get_by_role("tab", name="Output").click()
    bar.get_by_role("button", name="Show in the network").click()
    bar.get_by_role("button", name="Details").click()
    expect(bar.get_by_role("listitem").first).to_contain_text("s_nom 1,500 → 9")
    asset = schematic(page).get_by_role("button", name="Berlin load")
    expect(asset).to_have_attribute("data-proposed", "removed")
    # A change of the human goes on below the proposal.
    add(page, "Bus")
    form = new(page, "Bus")
    form.get_by_label("name", exact=True).fill("Kiel")
    form.get_by_role("button", name="Create").click()
    expect(listed(page, "Bus", "Kiel")).to_be_visible()
    expect(bar).to_contain_text("~1 changed")
    bar.get_by_role("button", name="Discard").click()
    expect(bar).to_be_hidden()
    expect(asset).not_to_have_attribute("data-proposed", "removed")


def test_the_agent_opens_panels(server: Any, page: Page) -> None:
    def is_open(name: str) -> None:
        if name in {"Map", "Schematic"}:
            expect(switch(page, name)).to_have_attribute("aria-pressed", "true")
            name = "Overview"
        tab = page.get_by_role("tab", name=name, exact=True)
        expect(tab).to_have_attribute("aria-selected", "true")

    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "select", components=[MUNICH])
    titles = {name: name.capitalize() for name in PANELS}
    titles["input_statistics"] = "Statistics"
    del titles["agent"]  # It is always visible.
    del titles["proposal"]  # It has no tab, and there is none now.
    # Not the schematic first, because it is open already.
    for name in sorted(titles, key=lambda name: name != "components"):
        in_thread(use_tool, server, "open_panel", panel=name)
        is_open(titles[name])
    shown = {"view": "components", "type": "Generator", "components": []}
    in_thread(use_tool, server, "show_overview", **shown)
    expect(page.get_by_role("row", name="Munich solar")).to_be_visible()


def test_the_agent_shows_the_table(server: Any, page: Page) -> None:
    shown = {"filter": "munich", "sort_by": "p_nom", "columns": ["p_nom_max"]}
    in_thread(
        use_tool, server, "show_table", type="Generator", descending=True, **shown
    )
    expect(page.get_by_label("Component type")).to_have_value("Generator")
    expect(page.get_by_label("Filter")).to_have_value("munich")
    header = page.get_by_role("columnheader", name="p_nom MW", exact=True)
    expect(header).to_have_attribute("aria-sort", "descending")
    cells = page.get_by_label(re.compile("^p_nom of "))
    values = [float(cell.input_value()) for cell in cells.all()]
    assert len(values) > 1
    assert values == sorted(values, reverse=True)
    expect(page.get_by_label(re.compile("^p_nom_max of ")).first).to_be_visible()

    load = {"type": "Load", "name": "Berlin load", "attribute": "p_set"}
    in_thread(use_tool, server, "show_time_series", **load)
    dialog = page.get_by_role("dialog", name="Time series")
    expect(dialog).to_contain_text("p_set of Berlin load")


def test_the_agent_shows_the_results(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    show = partial(in_thread, use_tool, server)
    snapshot = page.get_by_label("Snapshot", exact=True)

    scope = page.locator(".overview .scope")
    show("show_overview", drawing="map", components=[MUNICH], snapshot=3)
    expect(map_view(page)).to_be_visible()
    expect(scope).to_contain_text("Munich")
    expect(snapshot).to_have_value("3")
    show("show_overview", drawing="schematic", components=[])
    show("play_results", playing=True)
    expect(schematic(page)).to_be_visible()
    expect(scope).to_contain_text("Whole network")
    expect(page.get_by_role("button", name="Pause")).to_be_visible()
    expect(snapshot).to_have_value(re.compile("[1-9]"))
    show("show_overview", components=[MUNICH], snapshot=5)
    show("play_results", playing=True)
    expect(snapshot).to_have_value(re.compile(r"^([7-9]|1\d|2\d)$"))
    show("play_results", playing=False)
    expect(page.get_by_role("button", name="Play")).to_be_visible()
    # Everything else stays, and the agent knows it.
    expect(scope).to_contain_text("Munich")
    assert int(snapshot.input_value()) >= 7
    page.wait_for_timeout(500)
    view = server.session.view
    assert view["panel"] == "overview"
    assert view["overview"]["view"] == "time"
    assert str(view["time"]["snapshot"]) == snapshot.input_value()

    where = {"type": ["Generator"]}
    show("show_statistics", metric="supply", split_by="bus", where=where)
    panel = page.get_by_role("region", name="Statistics")
    expect(panel.get_by_role("heading", name="Supply")).to_be_visible()
    expect(panel.get_by_label("Split by")).to_have_value("bus")
    expect(panel.get_by_role("button", name="Filter (1)")).to_be_visible()
    show("show_statistics", metric="price", chart="time", components=[MUNICH])
    expect(panel.get_by_label("Chart", exact=True)).to_have_value("time")
    expect(panel.get_by_text("Only Munich")).to_be_visible()
    show("show_statistics", metric="total_cost", chart="map", components=[])
    expect(panel.get_by_label("Group by")).to_have_value("bus")
    expect(panel.get_by_role("button", name="Munich")).to_be_visible()
    before = spread(panel.locator(".spot"))
    show("look_at", zoom=2)
    page.wait_for_timeout(800)
    assert spread(panel.locator(".spot")) == pytest.approx(2 * before, rel=0.05)
    with page.expect_download() as download:
        in_thread(
            use_tool,
            server,
            "show_statistics",
            metric="capacity",
            chart="table",
            save_csv=True,
        )
    assert download.value.suggested_filename == "capacity.csv"
    assert "MW" in download.value.path().read_text()
    # A second request does not replace the first one.
    files: list[str] = []
    page.on("download", lambda file: files.append(file.suggested_filename))
    for metric in ("capacity", "total_cost"):
        call = {"metric": metric, "chart": "table", "save_csv": True}
        registry.call(server.session, "show_statistics", call, "agent")
    page.wait_for_timeout(1500)
    assert files == ["capacity.csv", "total_cost.csv"]


def spread(marks: Any) -> float:
    """The width of what is drawn, from the first to the last mark."""
    boxes = [mark.bounding_box() for mark in marks.all()]
    middles = [box["x"] + box["width"] / 2 for box in boxes]
    return max(middles) - min(middles)


def test_the_agent_looks_at_buses(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)

    def at(name: str) -> Any:
        page.wait_for_timeout(700)
        bars = schematic(page).locator(".busbar")
        return bars.filter(has_text=re.compile(f"^{name}$")).bounding_box()

    before = at("Munich")
    # Another view is open, which cannot follow.
    page.get_by_role("tab", name="Components").click()
    show("look_at", components=[MUNICH], drawing="schematic")
    assert at("Munich")["width"] > before["width"]
    view = schematic(page).bounding_box()
    middle = at("Munich")["x"] + at("Munich")["width"] / 2
    assert middle == pytest.approx(view["x"] + view["width"] / 2, abs=40)
    show("look_at")
    assert at("Munich")["width"] == pytest.approx(before["width"], rel=0.1)
    show("place_in_schematic", bus="Berlin", side="right of", beside="Munich")
    show("look_at")
    munich, berlin = at("Munich"), at("Berlin")
    assert berlin["x"] > munich["x"] + munich["width"]
    assert berlin["y"] == pytest.approx(munich["y"], abs=3)
    for bus, side in (("Berlin", "above"), ("Hamburg", "below")):
        move = {"bus": bus, "side": side, "beside": "Munich"}
        registry.call(server.session, "place_in_schematic", move, "agent")
    page.wait_for_timeout(300)
    show("look_at")
    assert at("Berlin")["y"] < at("Munich")["y"] < at("Hamburg")["y"]
    # However close, what it looks at is in the middle.
    show("look_at", components=[MUNICH], drawing="map", zoom=50)
    expect(map_view(page)).to_be_visible()
    page.wait_for_timeout(700)
    box = map_view(page).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    expect(page.get_by_role("tooltip")).to_have_text(re.compile("^Bus Munich"))


def test_energy_carriers_to_draw(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    bars = schematic(page).locator(".busbar")
    link = schematic(page).get_by_label("Link Hamburg storage electrolyser")
    show("look_at", open_composites="all")
    expect(link).to_have_count(1)
    everything = bars.count()
    opener = page.get_by_role("button", name="Energy carriers to draw")
    choice = page.get_by_role("group", name="Energy carriers to draw")

    def told(wanted: list[str] | None) -> None:
        eventually(page, lambda: server.session.view.get("carriers"), wanted)

    opener.click()
    choice.get_by_role("button", name="Only AC").click()
    expect(bars).to_have_count(6)
    expect(link).to_have_count(0)
    told(["AC"])
    expect(choice.get_by_role("checkbox", name="AC")).to_be_disabled()
    choice.get_by_role("checkbox", name="hydrogen").check()
    expect(bars).to_have_count(everything)
    expect(link).to_have_count(1)
    told(None)
    page.keyboard.press("Escape")

    # The agent does the same, also while another view is open.
    page.get_by_role("tab", name="Components").click()
    show("look_at", carriers=["hydrogen"])
    expect(bars).to_have_count(everything - 6)
    told(["hydrogen"])
    # The choice stays on the map, and with a selection that it leaves out.
    draw_as(page, "Map")
    expect(opener).to_contain_text("hydrogen")
    show("select", components=[MUNICH])
    page.get_by_role("button", name="Show the selection").click()
    told(None)
    show("look_at", carriers=["hydrogen"], drawing="schematic")
    told(["hydrogen"])
    # What the agent wants to show is drawn.
    show("look_at", components=[MUNICH])
    expect(bars.filter(has_text="Munich")).to_be_in_viewport()
    show("look_at", carriers=["AC"])
    expect(bars).to_have_count(6)
    show("look_at", carriers=[])
    expect(bars).to_have_count(everything)


def test_a_composite_is_one_element(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    human = partial(registry.call, server.session, actor="human")
    view = schematic(page)
    bars = view.locator(".busbar")
    row = view.locator(".asset").filter(has_text="Hamburg storage")
    frame = view.locator(".composite-frame")
    switch = page.get_by_role("button", name="folded")

    def told(wanted: list[str] | str) -> None:
        eventually(page, lambda: server.session.view.get("open_composites"), wanted)

    expect(row).to_have_count(1)
    expect(bars).to_have_count(6)
    told([])
    # A click selects all of it, and a second one shows its parts.
    row.click()
    group = {"group": "composite", "label": "Hamburg storage"}
    eventually(page, lambda: server.session.chosen["selected_groups"], [group])
    row.dblclick()
    expect(frame).to_have_count(1)
    expect(bars).to_have_count(7)
    told(["Hamburg storage"])
    menu_of(page).get_by_role("button", name="Show as one element").click()
    expect(row).to_have_count(1)
    menu_of(page).get_by_role("button", name="Show its 4 parts").click()
    frame.get_by_role("button", name="Fold Hamburg storage").click()
    expect(row).to_have_count(1)
    switch.click()
    expect(frame).to_have_count(1)
    told("all")

    # The agent does the same.
    show("look_at", open_composites=[])
    expect(row).to_have_count(1)
    show("look_at", open_composites=["Hamburg storage"])
    expect(frame).to_have_count(1)
    show("place_in_schematic", bus="Hamburg storage", side="right of", beside="Hamburg")
    page.wait_for_timeout(300)
    boxes = [frame.bounding_box(), bars.filter(has_text="Hamburg").first.bounding_box()]
    assert boxes[0]["x"] > boxes[1]["x"]
    show("look_at", open_composites=[])
    whole = {"type": "Composite", "name": "Hamburg storage"}
    show("look_at", components=[whole])
    expect(row).to_be_in_viewport()
    # To look at a part opens it.
    show("look_at", components=[{"type": "Bus", "name": "Hamburg storage h2"}])
    expect(bars.filter(has_text="Hamburg storage h2")).to_be_in_viewport()

    # Something else at a bus inside does not disappear with it.
    show("look_at", open_composites=[])
    values = {"bus": "Hamburg storage h2", "p_set": 5}
    load = {"type": "Load", "name": "Refuelling", "values": values}
    human("create_components", {"components": [load]})
    expect(bars).to_have_count(7)
    expect(view.locator(".asset").filter(has_text="Refuelling")).to_have_count(1)
    expect(view.get_by_label("Composite Hamburg storage")).to_have_count(1)
    # Its card can be moved like that of a bus.
    show("place_in_schematic", bus="Hamburg storage", side="below", beside="Munich")
    page.wait_for_timeout(300)
    card = bars.filter(has_text="Hamburg storage").bounding_box()
    assert card["y"] > bars.filter(has_text="Munich").bounding_box()["y"]


@pytest.mark.parametrize("size", [(1500, 950), (1100, 620), (900, 950)])
def test_no_bus_is_behind_the_buttons(
    server: Any, page: Page, size: tuple[int, int]
) -> None:
    # In the smallest one, the buttons take several rows.
    page.set_viewport_size({"width": size[0], "height": size[1]})
    in_thread(use_tool, server, "optimize")
    expect(page.get_by_role("status")).to_contain_text("Solved", timeout=60_000)
    for tab in ("Input", "Output"):
        page.get_by_role("tab", name=tab).click()
        corner, cards = page.locator(".corner"), schematic(page).locator(".bus-card")
        expect(cards).to_have_count(6)
        page.wait_for_timeout(500)
        boxes = [card.bounding_box() for card in cards.all()]
        above = corner.bounding_box()
        assert min(box["y"] for box in boxes) > above["y"] + above["height"]
    legend = page.locator(".legend").bounding_box()
    lowest = max(box["y"] + box["height"] for box in boxes)
    # The legend is above in a wide panel, and else below.
    if legend["y"] < boxes[0]["y"]:
        assert min(box["y"] for box in boxes) > legend["y"] + legend["height"]
    else:
        assert lowest < legend["y"]


@pytest.mark.parametrize("size", [(1500, 950), (1100, 620), (900, 950)])
def test_no_bus_of_the_map_is_behind_the_buttons(
    server: Any, page: Page, size: tuple[int, int]
) -> None:
    page.set_viewport_size({"width": size[0], "height": size[1]})
    in_thread(use_tool, server, "optimize")
    expect(page.get_by_role("status")).to_contain_text("Solved", timeout=60_000)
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


def test_a_proposal_marks_a_folded_composite(server: Any, page: Page) -> None:
    server.session.preview = True
    tank = {"type": "Store", "name": "Hamburg storage tank", "values": {"e_nom": 7}}
    in_thread(use_tool, server, "update_components", components=[tank])
    row = schematic(page).locator(".asset").filter(has_text="Hamburg storage")
    expect(row).to_have_attribute("data-proposed", "changed")


def test_a_deleted_composite_is_not_told_as_open(server: Any, page: Page) -> None:
    human = partial(registry.call, server.session, actor="human")
    frame = schematic(page).locator(".composite-frame")

    def told(wanted: list[str]) -> None:
        eventually(page, lambda: server.session.view.get("open_composites"), wanted)

    show = partial(in_thread, use_tool, server)
    show("look_at", open_composites=["Hamburg storage"])
    told(["Hamburg storage"])
    tank = {"type": "Store", "name": "Hamburg storage tank"}
    human("delete_components", {"components": [tank]})
    page.get_by_role("button", name="Confirm").click()
    expect(frame).to_have_count(0)
    told([])
    human("undo", {})
    expect(frame).to_have_count(1)
    told(["Hamburg storage"])


def test_a_composite_on_the_map(server: Any, page: Page) -> None:
    draw_as(page, "Map")
    page.wait_for_timeout(1000)
    expect(page.get_by_role("button", name="1 composite folded")).to_be_visible()
    before = map_view(page).screenshot()
    in_thread(use_tool, server, "look_at", open_composites="all")
    expect(page.get_by_role("button", name="Fold 1 composite")).to_be_visible()
    page.wait_for_timeout(500)
    assert map_view(page).screenshot() != before


def test_composites_in_the_other_views(server: Any, page: Page) -> None:
    # On the left, a composite is one entry at its bus.
    page.get_by_role("button", name="What is in AC", exact=True).click()
    page.get_by_role("button", name="What is in Hamburg", exact=True).click()
    page.get_by_role("button", name="Parts of Hamburg storage").click()
    expect(page.get_by_title("Store Hamburg storage tank")).to_be_visible()
    page.get_by_role("tab", name="Components").click()
    in_thread(use_tool, server, "show_table", type="Store", sort_by="composite")
    page.get_by_role("button", name="composite of Hamburg storage tank").click()
    group = {"group": "composite", "label": "Hamburg storage"}
    eventually(page, lambda: server.session.chosen["selected_groups"], [group])

    # Results are about the whole, and the drawing says what it takes from its bus.
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "show_overview", drawing="schematic")
    row = schematic(page).locator(".asset").filter(has_text="Hamburg storage")
    expect(row.locator("small")).to_contain_text("Wh")
    expect(page.locator(".scope strong")).to_have_text("Hamburg storage")


def test_what_is_new_is_drawn(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    bars = schematic(page).locator(".busbar")
    opener = page.get_by_role("button", name="Energy carriers to draw")

    def bus(name: str, carrier: str) -> dict[str, Any]:
        values = {"carrier": carrier, "x": 9, "y": 50}
        return {"type": "Bus", "name": name, "values": values}

    show("look_at", carriers=["hydrogen"])
    expect(bars).to_have_count(1)
    server.session.preview = True
    # A proposal is drawn, and stays when it is applied.
    show("create_components", components=[bus("Kiel", "AC")])
    expect(bars).to_have_count(2)
    page.get_by_role("button", name="Apply").click()
    expect(opener).to_contain_text("All energy carriers")
    expect(bars).to_have_count(7)
    # All means also what comes later.
    human = partial(registry.call, server.session, actor="human")
    human("create_components", {"components": [bus("Boiler", "heat")]})
    expect(bars).to_have_count(8)
    # Something new can be shown at once.
    human("look_at", {"carriers": ["heat"]})
    expect(bars).to_have_count(1)
    human("create_components", {"components": [bus("Ulm", "AC")]})
    human("look_at", {"components": [{"type": "Bus", "name": "Ulm"}]})
    expect(bars.filter(has_text="Ulm")).to_be_in_viewport()
    expect(opener).to_contain_text("2 of 3 carriers")


def test_the_agent_leaves_what_is_typed(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("show_table", type="Generator", sort_by="build_year")
    header = page.get_by_role("columnheader", name="build_year")
    expect(header).to_have_attribute("aria-sort", "ascending")
    cell = page.get_by_label("p_nom of Hamburg wind")
    before = cell.input_value()
    cell.select_text()
    page.keyboard.type("1")
    show("set_solver_settings", options={"time_limit": 60})
    page.wait_for_timeout(500)
    expect(cell).to_be_focused()
    page.keyboard.press("Escape")
    expect(cell).to_have_value(before)

    series = {"type": "Load", "name": "Berlin load", "attribute": "p_set"}
    show("show_time_series", **series)
    values = page.get_by_label("Values")
    expect(values).not_to_be_empty()
    values.fill("5")
    show("show_time_series", **series | {"name": "Munich load"})
    page.wait_for_timeout(500)
    expect(values).to_have_value("5")
    dialog = page.get_by_role("dialog", name="Time series")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_contain_text("p_set of Munich load")


def test_the_agent_catches_up_after_a_lost_connection(server: Any, page: Page) -> None:
    sockets: list[Any] = []

    def pass_on(socket: Any) -> None:
        sockets.append(socket)
        socket.connect_to_server()

    page.route_web_socket(re.compile("/ws/events"), pass_on)
    page.reload()
    expect(map_view(page)).to_be_visible()
    sockets[-1].close()
    registry.call(server.session, "open_panel", {"panel": "schematic"}, "agent")
    expect(schematic(page).get_by_text("Berlin", exact=True)).to_be_visible()


def test_the_agent_changes_the_solver_settings(server: Any, page: Page) -> None:
    options = {"solver": "ipm", "time_limit": 60, "mip_rel_gap": 0.07, "presolve": "on"}
    in_thread(use_tool, server, "set_solver_settings", options=options)
    in_thread(use_tool, server, "show_optimization")
    dialog = page.get_by_role("region", name="Solver", exact=True)
    expect(dialog.get_by_label("Method")).to_have_value("ipm")
    expect(dialog.get_by_label("Time limit, seconds")).to_have_value("60")
    expect(dialog.get_by_label("Accepted gap, %")).to_have_value("7")
    expect(dialog.get_by_label("More options")).to_have_value("presolve = on")


def test_the_agent_asks_before_it_applies(server: Any, page: Page) -> None:
    server.session.preview = True
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    in_thread(use_tool, server, "open_panel", panel="proposal")
    bar = page.get_by_role("region", name="Proposed changes")
    expect(bar.get_by_role("listitem")).to_contain_text("Bremen")
    version = server.session.proposal.state_id
    in_thread(use_tool, server, "apply_proposal", version=version)
    dialog = page.get_by_role("dialog", name="Confirmation")
    expect(dialog).to_contain_text("1 added: Bus 'Bremen'")
    assert "Bremen" not in server.session.network.buses.index
    dialog.get_by_role("button", name="Confirm").click()
    expect(bar).to_be_hidden()
    assert "Bremen" in server.session.network.buses.index


def test_talk_with_the_agent(monkeypatch: Any, request: Any) -> None:
    speech = FakeSpeech()
    speech.has_models = False
    speech.texts = ["Look at a wrong bus."]
    monkeypatch.setattr("gridduet.transport.server.Speech", lambda: speech)
    server = request.getfixturevalue("server")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH"),
            # This microphone beeps once a second.
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
            ],
        )
        page = browser.new_page()
        page.goto(f"{server.url}/#token={server.access.human_token}")
        voice = page.get_by_role("region", name="Voice")
        confirm = page.get_by_role("dialog").get_by_role("button", name="Confirm")
        in_thread(use_tool, server, "set_voice", voice="M2", listening=True)
        confirm.click()
        expect(voice.get_by_role("button", name="Download")).to_be_visible()
        eventually(
            page, lambda: server.session.view["voice"].get("status"), "no_models"
        )
        in_thread(use_tool, server, "set_voice", download=True)
        confirm.click()
        chat = page.get_by_role("log", name="Conversation")
        expect(chat).to_contain_text("Look at a wrong bus.")
        eventually(page, lambda: len(speech.spoken), 1)
        assert speech.spoken[0][::2] == ("There is no such bus.", "M2")
        assert server.session.view["voice"]["listening"]
        in_thread(use_tool, server, "set_voice", listening=False)
        expect(voice.get_by_role("button", name="Talk")).to_be_visible()
        browser.close()


def test_the_chat_helps_to_sign_in(page: Page) -> None:
    page.get_by_label("Message to the agent").fill("I did not sign in")
    page.get_by_role("button", name="Send").click()
    page.get_by_role("button", name="Open the terminal").click()
    expect(page.get_by_role("tab", name="Terminal")).to_have_attribute(
        "aria-selected", "true"
    )


def test_the_agent_does_not_interrupt_typing(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Line")
    cell = page.get_by_label("s_nom of Hamburg-Berlin")
    cell.select_text()
    page.keyboard.type("123")
    in_thread(use_tool, server, "open_panel", panel="map")
    expect(cell).to_have_count(0)
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Line")
    expect(cell).to_have_value("123")


def test_marks_go_away_with_the_proposal_while_offline(server: Any, page: Page) -> None:
    server.session.preview = True
    sockets: list[Any] = []

    def pass_on(socket: Any) -> None:
        sockets.append(socket)
        socket.connect_to_server()

    page.route_web_socket(re.compile("/ws/events"), pass_on)
    page.reload()
    draw_as(page, "Schematic")
    card = schematic(page).locator(".busbar", has_text="Bremen")
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    expect(card).to_be_visible()
    sockets[-1].close()
    registry.call(server.session, "discard_proposal", {}, "human")
    expect(schematic(page).get_by_text("Berlin", exact=True)).to_be_visible()
    expect(card).to_have_count(0)
    assert len(sockets) == 2


def test_scenarios_and_periods(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Scenarios and periods").click()
    page.get_by_label("First year of each period").fill("2030, 2040")
    page.get_by_role("button", name="Set periods").click()
    page.get_by_role("button", name="Scenarios and periods").click()
    page.get_by_role("button", name="Set scenarios").click()

    scenario = page.get_by_role("group", name="Scenario")
    expect(scenario.get_by_role("button", name="low")).to_have_attribute(
        "aria-pressed", "true"
    )
    page.get_by_role("button", name="only low").click()
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Generator")
    cell = page.get_by_role("table").first.get_by_label("p_nom of Hamburg wind")
    before = cell.input_value()
    cell.fill("77")
    cell.press("Enter")
    scenario.get_by_role("button", name="high").click()
    expect(cell).to_have_value(before)
    scenario.get_by_role("button", name="low").click()
    expect(cell).to_have_value("77")

    page.get_by_role("button", name="Optimize", exact=True).click()
    page.get_by_role("tab", name="Output").click()
    period = page.get_by_role("group", name="Period")
    period.get_by_role("button", name="2040").click()
    expect(period.get_by_role("button", name="2040")).to_have_attribute(
        "aria-pressed", "true"
    )
    slider = page.get_by_role("slider", name="Snapshot")
    expect(slider).to_have_attribute("max", "23", timeout=60_000)


def test_compare_networks(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply")
    area = page.get_by_role("region", name="Statistics")
    networks = page.get_by_role("group", name="Network")
    rows = networks.get_by_role("listitem")
    expect(rows).to_have_count(1)
    first = server.session.document

    # The copy is shown, and gets a name that fits.
    page.get_by_role("button", name="Add a network to compare").click()
    page.get_by_role("button", name="Duplicate this network").click()
    expect(rows).to_have_count(2)
    expect(rows.nth(1)).to_have_attribute("data-shown", "true")
    # The chart stays as it was.
    expect(area.get_by_role("heading", name="Supply")).to_be_visible()
    rows.nth(1).hover()
    rows.nth(1).get_by_role("button", name="Rename").click()
    page.keyboard.type("Coal exit")
    page.keyboard.press("Enter")
    expect(page.get_by_role("banner")).to_contain_text("Coal exit")

    # A click with Ctrl compares it with the other one, which stays in the views.
    base = rows.nth(0).get_by_role("button").first
    base.click(modifiers=["Control"])
    expect(base).to_have_attribute("aria-pressed", "true")
    bars = area.get_by_role("figure").get_by_role("button")
    expect(bars.first).to_have_accessible_name(re.compile(r"Coal exit [\d.]+$"))
    expect(page.get_by_role("banner")).to_contain_text("Coal exit")
    assert server.session.cases.networks == [server.session.document.id, first.id]
    area.get_by_label("Compare", exact=True).select_option("network")
    expect(area.get_by_text("Difference to Coal exit", exact=True)).to_be_visible()

    # The agent does the same, and closing one ends the comparison.
    show("show_cases", networks=[first.id])
    expect(rows.nth(0)).to_have_attribute("data-shown", "true")
    expect(area.get_by_label("Compare", exact=True)).to_have_count(0)
    rows.nth(1).hover()
    rows.nth(1).get_by_role("button", name="Close").click()
    dialog = page.get_by_role("dialog", name="Confirmation")
    expect(dialog).to_contain_text("Close 'Coal exit'")
    dialog.get_by_role("button", name="Confirm").click()
    expect(rows).to_have_count(1)


def test_compare_scenarios_and_periods(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    call = partial(registry.call, server.session, actor="human")
    call("set_scenarios", {"weights": {"calm": 0.5, "windy": 0.5}})
    call("set_investment_periods", {"years": [2030, 2040]})
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply")
    area = page.get_by_role("region", name="Statistics")
    bars = area.get_by_role("figure").get_by_role("button")
    expect(bars.first).to_have_accessible_name(re.compile(r"^\w+ [\d.]+$"))

    # A click with Ctrl adds a scenario, which only the statistics show.
    scenario = page.get_by_role("group", name="Scenario")
    windy = scenario.get_by_role("button", name="windy")
    windy.click(modifiers=["Control"])
    expect(windy).to_have_attribute("aria-pressed", "true")
    expect(bars.first).to_have_accessible_name(re.compile(r"calm [\d.]+$"))
    expect(bars.nth(1)).to_have_accessible_name(re.compile(r"windy [\d.]+$"))
    cases = page.get_by_role("region", name="Cases")
    expect(cases).to_contain_text("Other views show calm, 2030.")
    assert server.session.cases.scenarios == ["calm", "windy"]
    assert server.session.scenario == "calm"

    area.get_by_label("Compare", exact=True).select_option("scenario")
    expect(area.get_by_text("Difference to calm", exact=True)).to_be_visible()
    area.get_by_label("Compare", exact=True).select_option("")
    area.get_by_label("Chart").select_option("time")
    for name in ("calm", "windy"):
        expect(
            area.get_by_role("img", name=f"Supply over time, {name}")
        ).to_be_visible()

    # The agent chooses the same, and what the human sees follows.
    show("show_cases", periods=[2040, 2030], total=True, scenarios=[], expected=True)
    period = page.get_by_role("group", name="Period")
    expect(period.get_by_role("button", name="All", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )
    expect(windy).to_have_attribute("aria-pressed", "false")
    expect(area.get_by_role("img", name="Supply over time, 2040")).to_be_visible()
    area.get_by_label("Chart").select_option("table")
    expect(area.get_by_role("columnheader", name="All periods")).to_be_visible()

    # A plain click goes back to one of them.
    windy.click()
    period.get_by_role("button", name="2030").click()
    expect(area.get_by_role("columnheader", name="Supply")).to_be_visible()
    assert (server.session.scenario, server.session.period) == ("windy", 2030)


def test_typed_values_stay_in_their_scenario(server: Any, page: Page) -> None:
    call = partial(registry.call, server.session, actor="human")
    call("set_scenarios", {"weights": {"calm": 0.5, "windy": 0.5}})
    page.get_by_role("button", name="only calm").click()
    listed(page, "Generator", "Hamburg wind").click()
    expect(title(page)).to_have_text("Hamburg wind")
    page.keyboard.press("Control+e")
    field = page.get_by_label("p_nom of Hamburg wind", exact=True)
    before = field.input_value()
    field.fill("123")
    scenario = page.get_by_role("group", name="Scenario")
    scenario.get_by_role("button", name="windy").click()
    expect(field).to_have_value(before)
    power = lambda: server.session.network.generators.p_nom["calm", "Hamburg wind"]  # noqa: E731
    eventually(page, power, 123)
    assert server.session.network.generators.p_nom["windy", "Hamburg wind"] == 6000

    # Another network starts with edits in all scenarios.
    expect(page.get_by_role("button", name="only windy")).to_have_attribute(
        "aria-pressed", "true"
    )
    call("new_network", {"template": "example"})
    for pending in list(server.session.pending):
        registry.resolve(server.session, pending, True)
    call("set_scenarios", {"weights": {"calm": 0.5, "windy": 0.5}})
    expect(page.get_by_role("button", name="only windy")).to_have_attribute(
        "aria-pressed", "false"
    )


def test_apply_scenarios_of_the_agent(server: Any, page: Page) -> None:
    server.session.preview = True
    weights = {"calm": 0.5, "windy": 0.5}
    in_thread(use_tool, server, "set_scenarios", weights=weights)
    in_thread(use_tool, server, "propose_changes", title="Two winds")
    bar = page.get_by_role("region", name="Proposed changes")
    expect(bar).to_contain_text("calm 0.5, windy 0.5")
    bar.get_by_role("button", name="Apply").click()
    expect(page.get_by_role("group", name="Scenario")).to_be_visible()


def test_groups_are_made_and_selected(server: Any, page: Page) -> None:
    listed(page, "Technology", "lignite").click()
    eventually(page, lambda: len(server.session.selection), 2)
    expect(listed(page, "Technology", "lignite")).to_have_attribute(
        "aria-pressed", "true"
    )
    listed(page, "Technology", "lignite").hover()
    page.get_by_role("button", name="Edit lignite", exact=True).click()
    expect(page.get_by_label("co2_emissions of lignite")).to_be_focused()
    assert server.session.selection == [{"type": "Carrier", "name": "lignite"}]

    explorer(page).get_by_role("button", name="Add to the groups").click()
    page.get_by_role("button", name="New group").click()
    dialog = page.get_by_role("dialog", name="New group")
    dialog.get_by_label("Name", exact=True).fill("p_nom")
    dialog.get_by_label("Label 1", exact=True).fill("north")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog.get_by_role("alert")).to_contain_text("p_nom")
    dialog.get_by_label("Name", exact=True).fill("region")
    dialog.get_by_label("color of label 1").fill("#2f6db5")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog).to_be_hidden()

    listed(page, "Bus", "Hamburg").click()
    north = listed(page, "region", "north")
    north.hover()
    page.get_by_role("button", name="Put the selection into north").click()
    expect(north).to_contain_text("3")
    north.click()
    eventually(page, lambda: len(server.session.selection), 3)

    region = explorer(page).get_by_role("region", name="region")
    region.locator(".toggle").hover()
    page.get_by_role("button", name="Edit the group region").click()
    dialog = page.get_by_role("dialog", name="Group region")
    dialog.get_by_label("Label 1", exact=True).fill("coast")
    dialog.get_by_role("button", name="Apply").click()
    expect(listed(page, "region", "coast")).to_contain_text("3")
    assert server.session.network.buses.region["Hamburg"] == "coast"


def test_energy_carriers_open_to_buses_and_components(server: Any, page: Page) -> None:
    count_of = lambda: len(server.session.selection)  # noqa: E731
    # Among the components, a bus is only itself.
    listed(page, "Bus", "Hamburg").click()
    eventually(page, count_of, 1)

    tree = explorer(page).get_by_role("region", name="Energy carrier")
    tree.get_by_role("button", name="What is in AC").click()
    tree.get_by_role("button", name="What is in Hamburg").click()
    # In the groups, it stands for all that is attached to it.
    tree.get_by_role("button", name="Hamburg", exact=True).click()
    eventually(page, count_of, 7)
    leaf = tree.get_by_role("button", name="Hamburg wind", exact=True)
    expect(leaf).to_have_attribute("aria-pressed", "true")
    leaf.click()
    expect(title(page)).to_have_text("Hamburg wind")
    tree.get_by_role("button", name="AC", exact=True).click()
    types = (*ATTACHED, "links")
    # All but the bus and the tank of the hydrogen storage. Its links are in both.
    count = sum(server.session.network.c[t].static.shape[0] for t in types) - 2
    eventually(page, count_of, count)
    berlin = tree.get_by_role("button", name="Berlin", exact=True)
    expect(berlin).to_have_attribute("aria-pressed", "true")

    wind = {"type": "Generator", "name": "Hamburg wind"}
    registry.call(server.session, "delete_components", {"components": [wind]}, "human")
    for pending in list(server.session.pending):
        registry.resolve(server.session, pending, True)
    expect(leaf).to_have_count(0)


def test_the_table_has_the_headings_of_the_panel(page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    types = page.get_by_label("Component type")
    expect(types.locator("optgroup[label=Components] option").first).to_have_text(
        "Bus (7)"
    )
    groups = types.locator("optgroup[label=Groups] option")
    expect(groups).to_have_text(["Carrier (7)"])


def test_a_composite_from_the_example(server: Any, page: Page) -> None:
    explorer(page).get_by_role("button", name="Add to the components").click()
    page.get_by_role("button", name="New composite type").click()
    page.get_by_role("dialog").get_by_role("button", name="Define").click()
    expect(explorer(page).get_by_role("region", name="battery")).to_be_visible()
    add(page, "battery")
    dialog = page.get_by_role("dialog", name="New battery")
    dialog.get_by_label("name", exact=True).fill("big")
    dialog.get_by_label("bus", exact=True).select_option("Berlin")
    dialog.get_by_role("button", name="Create").click()
    expect(title(page)).to_have_text("big")
    eventually(page, lambda: len(server.session.selection), 4)
    listed(page, "battery", "big").hover()
    page.get_by_role("button", name="Edit big").click()
    dialog = page.get_by_role("dialog", name="big")
    dialog.get_by_label("efficiency").fill("0.8")
    dialog.get_by_role("button", name="Apply").click()
    expect(dialog).to_be_hidden()
    links = server.session.network.links
    assert list(links.efficiency[["big charger", "big discharger"]]) == [0.8, 0.8]


def test_the_composites_are_compared(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Composites").click()
    view = page.get_by_role("region", name="Composites")
    storage = view.get_by_role("article", name="hydrogen_storage")
    parts = storage.get_by_role("img", name="Parts of hydrogen_storage")
    for part in ("bus", "electrolyser", "fuel_cell", "h2", "tank"):
        expect(parts.get_by_text(part, exact=True)).to_be_visible()
    expect(storage.get_by_text("feeds the fuel cell")).to_be_visible()

    storage.get_by_role("button", name="Add").click()
    dialog = page.get_by_role("dialog", name="New hydrogen_storage")
    dialog.get_by_label("name", exact=True).fill("Munich storage")
    dialog.get_by_label("bus", exact=True).select_option("Munich")
    dialog.get_by_role("button", name="Create").click()
    row = storage.get_by_role("row", name="Munich storage")
    expect(row).to_have_attribute("aria-selected", "true")

    # Its menu leads to the parameters and to its parts.
    page.keyboard.press("Control+1")
    menu_of(page).get_by_role("button", name="Edit its parameters").click()
    dialog = page.get_by_role("dialog", name="Munich storage")
    dialog.get_by_label("min_hours").fill("30")
    dialog.get_by_role("button", name="Apply").click()
    expect(dialog).to_have_count(0)
    menu_of(page).get_by_role("button", name="Show its 4 parts").click()
    frame = schematic(page).locator(".composite-frame", has_text="Munich storage")
    expect(frame).to_be_visible()
    page.keyboard.press("Control+3")
    expect(row.get_by_role("cell", name="30", exact=True)).to_be_visible()

    # A part leads back to the whole.
    page.keyboard.press("Control+1")
    listed(page, "Store", "Munich storage tank").click()
    expect(title(page)).to_have_text("Munich storage tank")
    menu_of(page).get_by_role("button", name="All of Munich storage").click()
    expect(title(page)).to_have_text("Munich storage")


def test_a_composite_is_edited_in_one_scenario(server: Any, page: Page) -> None:
    weights = {"calm": 0.5, "windy": 0.5}
    registry.call(server.session, "set_scenarios", {"weights": weights}, "human")
    scenario = page.get_by_role("group", name="Scenario")
    scenario.get_by_role("button", name="windy", exact=True).click()
    page.get_by_role("button", name="only windy").click()
    listed(page, "hydrogen_storage", "Hamburg storage").click()
    expect(title(page)).to_have_text("Hamburg storage")
    page.keyboard.press("Control+e")
    dialog = page.get_by_role("dialog", name="Hamburg storage")
    dialog.get_by_label("cost_electrolyser").fill("55")
    dialog.get_by_role("button", name="Apply").click()
    expect(dialog).to_have_count(0)
    cost = server.session.network.links.capital_cost
    assert cost["windy", "Hamburg storage electrolyser"] == 55
    assert cost["calm", "Hamburg storage electrolyser"] == 20


def test_the_agent_adds_a_composite_and_shows_it(server: Any, page: Page) -> None:
    arguments = {"type": "hydrogen_storage", "name": "b", "values": {"bus": "Berlin"}}
    in_thread(use_tool, server, "edit_composite", **arguments)
    in_thread(use_tool, server, "open_panel", panel="composites")
    in_thread(use_tool, server, "select", groups=[{"group": "composite", "label": "b"}])
    view = page.get_by_role("region", name="Composites")
    row = view.get_by_role("row", name="Berlin")
    expect(row).to_have_attribute("aria-selected", "true")


def test_the_agent_selects_a_group(server: Any, page: Page) -> None:
    labels = {"north": {}, "south": {}}
    in_thread(use_tool, server, "edit_group", name="region", labels=labels)
    bus = {"type": "Bus", "name": "Munich"}
    arguments = {"group": "region", "label": "south", "components": [bus]}
    in_thread(use_tool, server, "assign_group", **arguments)
    in_thread(
        use_tool, server, "select", groups=[{"group": "region", "label": "south"}]
    )
    south = listed(page, "region", "south")
    expect(south).to_have_attribute("aria-pressed", "true")
    expect(title(page)).to_have_text("south")
    eventually(page, lambda: len(server.session.selection), 5)


def test_find_opens_the_lists(page: Page) -> None:
    page.get_by_label("Find a component").fill("lign")
    panel = explorer(page)
    expect(panel.get_by_role("button", name="Berlin lignite")).to_be_visible()
    expect(panel.get_by_role("button", name="lignite", exact=True)).to_be_visible()
    expect(panel.get_by_role("region", name="Load")).to_have_count(0)


def test_a_group_dialog_notices_the_agent(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "edit_group", name="region", labels={"north": {}})
    region = explorer(page).get_by_role("region", name="region")
    region.locator(".toggle").hover()
    page.get_by_role("button", name="Edit the group region").click()
    dialog = page.get_by_role("dialog", name="Group region")
    rename = {"north": "coast"}
    in_thread(use_tool, server, "edit_group", name="region", rename=rename)
    expect(dialog.get_by_role("button", name="Apply")).to_be_disabled()
    dialog.get_by_role("button", name="Load it again").click()
    expect(dialog.get_by_label("Label 1", exact=True)).to_have_value("coast")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(region.locator(".toggle")).to_be_focused()

    region.locator(".toggle").hover()
    page.get_by_role("button", name="Edit the group region").click()
    in_thread(use_tool, server, "remove_group", name="region")
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_a_click_does_not_overtake_what_was_typed(server: Any, page: Page) -> None:
    session = server.session
    typed_in = session.document
    registry.call(session, "duplicate_network", {"name": "Copy"}, "human")
    page.get_by_role("tab", name="Optimization").click()
    first = page.get_by_role("region", name="What to optimize").get_by_label(
        "First snapshot"
    )
    expect(first).to_have_value("2030-06-01T00:00")
    copy = session.document
    assert copy is not typed_in

    def late(route: Route) -> None:
        time.sleep(1)
        route.continue_()

    page.route("**/set_optimization_settings", late)
    first.fill("2030-06-01T04:00")
    # This ends the typing and shows the other network at the same time.
    page.get_by_role("button", name="Six German cities").first.click()
    eventually(page, lambda: session.document is typed_in, True)
    shown = [read(d.network)["snapshots"] for d in (copy, typed_in)]
    assert shown == [{"first": "2030-06-01T04:00:00"}, {}]


def hold_first(page: Page, *names: str) -> tuple[list[str], list[Route]]:
    """Note the calls of these actions, and hold the first one back."""
    sent: list[str] = []
    held: list[Route] = []

    def follow(route: Route) -> None:
        sent.append(route.request.url.rsplit("/", 1)[-1])
        if held:
            route.continue_()
        else:
            held.append(route)

    page.route(re.compile(f"/api/actions/({'|'.join(names)})$"), follow)
    return sent, held


def test_a_click_does_not_overtake_a_selection(server: Any, page: Page) -> None:
    registry.call(server.session, "duplicate_network", {"name": "Copy"}, "human")
    berlin, munich = (listed(page, "Bus", name) for name in ("Berlin", "Munich"))
    sent, held = hold_first(page, "select", "show_cases")
    berlin.click()
    munich.click()
    page.get_by_role("button", name="Six German cities").first.click()
    eventually(page, lambda: len(held), 1)
    held[0].continue_()
    eventually(page, lambda: sent, ["select", "select", "show_cases"])


def test_delete_is_about_the_network_that_is_shown(server: Any, page: Page) -> None:
    session = server.session
    first = session.document
    registry.call(session, "duplicate_network", {"name": "Copy"}, "human")
    copy = session.document
    gas = listed(page, "Generator", "Munich gas")
    sent, held = hold_first(page, "select", "show_cases", "delete_components")
    gas.click()
    page.keyboard.press("Delete")
    page.get_by_role("button", name="Six German cities").first.click()
    eventually(page, lambda: len(held), 1)
    held[0].continue_()
    eventually(page, lambda: sent, ["select", "delete_components", "show_cases"])
    eventually(page, lambda: session.document is first, True)
    [question] = session.pending.values()
    assert (question.action, question.network) == ("delete_components", copy.id)


def test_a_quick_undo_is_seen_in_the_table(server: Any, page: Page) -> None:
    lines = lambda: server.session.network.lines.s_nom["Berlin-Munich"]  # noqa: E731
    in_thread(use_tool, server, "show_table", type="Line")
    cell = page.get_by_label("s_nom of Berlin-Munich")
    before = lines()
    expect(cell).to_have_value(f"{before:g}")
    held: list[Route] = []
    page.route("**/get_components", held.append)
    cell.fill("777")
    cell.press("Enter")
    eventually(page, lambda: (lines(), len(held)), (777, 1))
    page.get_by_role("button", name="Undo").click()
    eventually(page, lambda: (lines(), len(held)), (before, 2))
    for route in held:
        route.continue_()
    page.unroute("**/get_components")
    expect(cell).to_have_value(f"{before:g}")
    # The same value again is a new change.
    cell.fill("777")
    cell.press("Enter")
    eventually(page, lines, 777)


def test_the_arguments_of_the_optimization(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Optimization").click()
    settings = page.get_by_role("region", name="What to optimize")
    first = settings.get_by_label("First snapshot")
    expect(first).to_have_value("2030-06-01T00:00")
    settings.get_by_label("Transmission losses").select_option("secants")
    tolerance = settings.get_by_label("Tolerance, MW")
    tolerance.fill("0.5")
    tolerance.press("Enter")
    expect(page.get_by_role("button", name="Reset")).to_be_visible()
    # The click on Optimize ends the typing, and the run already has the new value.
    first.fill("2030-06-01T18:00")
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(page.get_by_role("img", name="new")).to_be_visible()
    expect(settings).to_contain_text("Optimizes 6 of 24 snapshots.")
    n = server.session.results
    assert len(n.snapshots) == 6
    assert (n.lines_t.p0 + n.lines_t.p1).sum().sum() > 0
    # Two quick changes do not undo each other.
    last = settings.get_by_label("Last snapshot")
    first.fill("2030-06-01T06:00")
    last.fill("2030-06-01T18:00")
    last.press("Enter")
    expect(settings).to_contain_text("Optimizes 13 of 24 snapshots.")
    # The field shows what the server made of it.
    last.fill("2030-07-15T00:00")
    last.press("Enter")
    expect(last).to_have_value("2030-06-01T23:00")
    first.fill("2030-06-01T18:00")
    first.press("Enter")
    expect(settings).to_contain_text("Optimizes 6 of 24 snapshots.")
    # What does not fit goes back.
    last.fill("2030-06-01T03:00")
    last.press("Enter")
    expect(page.get_by_text("is before the first one")).to_be_visible()
    expect(last).to_have_value("2030-06-01T23:00")
    settings.get_by_role("button", name="Reset").click()
    expect(first).to_have_value("2030-06-01T00:00")
    page.get_by_role("button", name="Undo").click()
    expect(first).to_have_value("2030-06-01T18:00")
    # What is typed last belongs to the network that is shown then.
    shown = server.session.document.id
    copy = {"name": "Copy"}
    registry.call(server.session, "duplicate_network", copy, "human")
    # Its settings are the same, so they do not tell that the page shows it.
    opened = page.locator('button.network[aria-pressed="true"]')
    expect(opened).to_contain_text("Copy")
    expect(first).to_have_value("2030-06-01T18:00")
    first.fill("2030-06-01T04:00")
    last.fill("2030-06-01T10:00")
    page.get_by_role("button", name="Six German cities").first.click()
    expect(first).to_have_value("2030-06-01T18:00")
    kept = {d.id: read(d.network)["snapshots"] for d in server.session.documents}
    assert kept.pop(shown) == {"first": "2030-06-01T18:00:00"}
    ends = {"first": "2030-06-01T04:00:00", "last": "2030-06-01T10:00:00"}
    assert list(kept.values()) == [ends]


def test_a_quick_undo_is_seen_in_the_field(server: Any, page: Page) -> None:
    def slowly(route: Any) -> None:
        # The server has answered already, but the page does not know it yet.
        answer = route.fetch()
        time.sleep(0.2)
        route.fulfill(response=answer)

    page.get_by_role("tab", name="Optimization").click()
    first = page.get_by_label("First snapshot")
    expect(first).to_have_value("2030-06-01T00:00")
    for name in ("get_optimization_settings", "set_optimization_settings"):
        page.route(f"**/api/actions/{name}", slowly)
        first.fill("2030-06-01T04:00")
        first.press("Enter")
        page.get_by_role("button", name="Undo").click()
        expect(page.get_by_role("button", name="Redo")).to_be_enabled()
        expect(first).to_have_value("2030-06-01T00:00")
        page.wait_for_timeout(700)
        expect(first).to_have_value("2030-06-01T00:00")


def test_a_field_with_the_cursor_follows_the_agent(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Optimization").click()
    first = page.get_by_label("First snapshot")
    first.click()
    change = partial(in_thread, use_tool, server, "set_optimization_settings")
    change(snapshots={"first": "2030-06-01T06:00"})
    expect(first).to_have_value("2030-06-01T06:00")
    # Leaving it does not take that back.
    page.get_by_role("heading", name="What to optimize").click()
    page.wait_for_timeout(300)
    expect(first).to_have_value("2030-06-01T06:00")
    kept = {"first": "2030-06-01T06:00:00"}
    assert read(server.session.network)["snapshots"] == kept
    # What is typed stays when the agent changes something.
    first.fill("2030-06-01T08:00")
    change(objective_scaling=0.1)
    page.wait_for_timeout(300)
    expect(first).to_have_value("2030-06-01T08:00")
    first.press("Escape")
    expect(first).to_have_value("2030-06-01T06:00")
    # Another window comes to the front, which saves, but the cursor stays in the field.
    first.fill("2030-06-01T04:00")
    first.dispatch_event("focusout")
    expect(page.get_by_text("Optimizes 20 of 24 snapshots.")).to_be_visible()
    change(snapshots={"first": "2030-06-01T09:00"})
    expect(first).to_have_value("2030-06-01T09:00")
    page.get_by_role("heading", name="What to optimize").click()
    page.wait_for_timeout(300)
    kept = {"first": "2030-06-01T09:00:00"}
    assert read(server.session.network)["snapshots"] == kept


def test_the_agent_sets_the_arguments(server: Any, page: Page) -> None:
    server.session.preview = True
    losses = {"mode": "tangents", "segments": 4}
    change = partial(use_tool, server, "set_optimization_settings")
    in_thread(change, transmission_losses=losses, objective_scaling=0.01)
    bar = page.get_by_role("region", name="Proposed changes")
    bar.get_by_role("button", name="Details").click()
    expect(bar).to_contain_text("Transmission losses: tangents, segments 4")
    in_thread(use_tool, server, "show_optimization", part="settings")
    settings = page.get_by_role("region", name="What to optimize")
    expect(settings.get_by_label("Transmission losses")).to_have_value("off")
    bar.get_by_role("button", name="Apply").click()
    expect(settings.get_by_label("Transmission losses")).to_have_value("tangents")
    expect(settings.get_by_label("Segments")).to_have_value("4")
    expect(settings.get_by_label("Scale of the objective")).to_have_value("0.01")


def test_a_custom_constraint_from_an_example(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Optimization").click()
    panel = page.get_by_role("region", name="Optimization")
    panel.get_by_role("button", name="New constraint").click()
    panel.get_by_role("button", name="Give each generator its own limit").click()
    text = panel.get_by_label("Definition")
    good = text.input_value()
    text.fill(good.replace("sum(generators_p ", "sum(generator_p "))
    panel.get_by_role("button", name="Add", exact=True).click()
    expect(panel.get_by_role("alert")).to_contain_text("Did you mean")
    # What is typed stays while another tab is open.
    page.get_by_role("tab", name="Components").click()
    page.get_by_role("tab", name="Optimization").click()
    text.fill(good)
    panel.get_by_role("button", name="Add", exact=True).click()
    expect(
        panel.get_by_role("heading", name="energy_budget", exact=True)
    ).to_be_visible()
    value = panel.get_by_label("Cologne lignite")
    value.fill("9000")
    value.press("Enter")
    expect(page.get_by_role("button", name="Undo")).to_be_enabled()
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(page.get_by_role("img", name="new")).to_be_visible()
    made = server.session.solved.generators_t.p["Cologne lignite"].sum()
    assert made == pytest.approx(9000, abs=1)
    panel.get_by_role("button", name="Remove").click()
    expect(panel.get_by_text("None yet.")).to_be_visible()
    assert list(server.session.network.optimize.overrides) == []


def test_a_rule_of_pypsa_is_changed_and_switched_off(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Optimization").click()
    panel = page.get_by_role("region", name="Optimization")
    panel.get_by_role("button", name="Formulation").click()
    panel.get_by_label("Search the formulation").fill("generators_ramp_limit_up")
    rule = panel.get_by_role("listitem", name="generators_ramp_limit_up", exact=True)
    rule.get_by_role("button", name="Switch off").click()
    expect(
        panel.get_by_role("heading", name="no_generators_ramp_limit_up")
    ).to_be_visible()
    expect(panel.get_by_text("removes the constraint")).to_be_visible()
    panel.get_by_role("button", name="Formulation").click()
    panel.get_by_label("Kind").select_option("objective")
    panel.get_by_label("Search the formulation").fill("")
    panel.get_by_role("button", name="Change").click()
    text = panel.get_by_label("Definition")
    text.fill(text.input_value().replace("total_cost", "2 * total_cost"))
    panel.get_by_role("button", name="Add", exact=True).click()
    expect(panel.get_by_text("changes the objective")).to_be_visible()
    stored = server.session.network.optimize.overrides
    assert stored["own_objective"]["objective"]["expression"] == "2 * total_cost"


def test_the_agent_proposes_and_shows_a_constraint(server: Any, page: Page) -> None:
    server.session.preview = True
    definition = "constraints: {generators_ramp_limit_up: null}"
    in_thread(use_tool, server, "set_override", name="no_ramps", definition=definition)
    bar = page.get_by_role("region", name="Proposed changes")
    expect(bar).to_contain_text("New custom constraint no_ramps")
    bar.get_by_role("button", name="Details").click()
    expect(bar.locator("pre")).to_contain_text("generators_ramp_limit_up: null")
    in_thread(use_tool, server, "show_optimization", override="no_ramps")
    panel = page.get_by_role("region", name="Optimization")
    expect(panel.get_by_text("The agent proposes this.")).to_be_visible()
    bar.get_by_role("button", name="Apply").click()
    expect(panel.get_by_label("Definition")).to_have_value(re.compile("null"))
    # What the human types is not lost when the agent changes the same.
    panel.get_by_label("Definition").fill("constraints: {}")
    other = "constraints: {generators_ramp_limit_down: null}"
    server.session.preview = False
    change = partial(use_tool, server, "set_override", name="no_ramps")
    in_thread(change, definition=other, replace=True)
    expect(panel.get_by_text("This has changed meanwhile.")).to_be_visible()
    expect(panel.get_by_label("Definition")).to_have_value("constraints: {}")
    panel.get_by_role("button", name="Discard changes").click()
    expect(panel.get_by_label("Definition")).to_have_value(re.compile("down"))
    in_thread(use_tool, server, "show_optimization", search="ramp", kind="constraints")
    expect(panel.get_by_label("Search the formulation")).to_have_value("ramp")


def test_drafts_of_constraints_are_not_lost(server: Any, page: Page) -> None:
    definition = "constraints: {generators_ramp_limit_up: null}"
    registry.call(
        server.session,
        "set_override",
        {"name": "ramps", "definition": definition},
        "human",
    )
    page.get_by_role("tab", name="Optimization").click()
    panel = page.get_by_role("region", name="Optimization")
    text = panel.get_by_label("Definition")
    panel.get_by_role("button", name="New constraint").click()
    panel.get_by_role("button", name="Require a share for a carrier").click()
    text.fill("mine: 1")
    # Another one from the formulation does not replace it.
    panel.get_by_role("button", name="Formulation").click()
    panel.get_by_label("Kind").select_option("objective")
    panel.get_by_role("button", name="Change", exact=True).click()
    expect(text).to_have_value(re.compile("total_cost"))
    panel.get_by_role("button", name="minimum_share").click()
    expect(text).to_have_value("mine: 1")
    # Neither does undo.
    panel.get_by_role("button", name="ramps").click()
    text.fill("changed: 1")
    page.get_by_role("button", name="Undo").click()
    expect(panel.get_by_role("button", name="Add", exact=True)).to_be_visible()
    expect(text).to_have_value("changed: 1")


def test_an_infinite_value_stays(server: Any, page: Page) -> None:
    definition = """
parameters: {generators_cap: {description: x, dims: [generator], missing: absent}}
"""
    arguments = {"name": "cap", "definition": definition}
    registry.call(server.session, "set_override", arguments, "human")
    server.session.network.c.generators.static["cap"] = float("inf")
    page.get_by_role("tab", name="Optimization").click()
    panel = page.get_by_role("region", name="Optimization")
    panel.get_by_role("button", name="cap").click()
    field = panel.get_by_label("Munich gas")
    expect(field).to_have_attribute("placeholder", "∞")
    steps = len(server.session.undo_steps)
    field.click()
    field.press("Tab")
    page.wait_for_timeout(500)
    assert len(server.session.undo_steps) == steps


def palette(page: Page) -> Any:
    return page.get_by_role("dialog", name="Commands")


def test_keys_go_to_the_panels(server: Any, page: Page) -> None:
    keys = page.keyboard
    message = page.get_by_label("Message to the agent")
    keys.press("Control+i")
    expect(message).to_be_focused()
    message.fill("Hello")

    # From within a field, to a tab that has the cursor then.
    for key, name in [
        ("2", "Components"),
        ("3", "Composites"),
        ("4", "Optimization"),
        ("5", "Statistics"),
        ("6", "Overview"),
        ("7", "Statistics"),
        ("8", "Changes"),
        ("9", "Report"),
    ]:
        keys.press(f"Control+{key}")
        tab = page.get_by_role("tab", name=name, exact=True)
        expect(tab).to_have_attribute("aria-selected", "true")
        expect(tab).to_be_focused()
        expect(tab).to_have_attribute("title", f"{name} (Ctrl+{key})")
    expect(message).to_have_value("Hello")
    keys.press("Control+1")
    expect(schematic(page)).to_be_visible()

    # To the values of the selection, or of the first component of a type.
    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(title(page)).to_have_text("Munich")
    keys.press("Control+e")
    focused = page.locator(".grid-box :focus")
    expect(focused).to_have_attribute("aria-label", re.compile("of Munich$"))
    # That is done, so the cursor does not move with the next selection.
    message.click()
    wind = {"type": "Generator", "name": "Hamburg wind"}
    in_thread(use_tool, server, "select", components=[wind])
    expect(page.get_by_label("Component type")).to_have_value("Generator")
    page.wait_for_timeout(300)
    expect(message).to_be_focused()

    keys.press("Control+j")
    log = page.get_by_role("tab", name="Log", exact=True)
    expect(log).to_have_attribute("aria-selected", "true")
    keys.press("Control+j")
    expect(log).to_have_attribute("aria-selected", "false")


def test_the_agent_opens_a_panel_without_the_cursor(server: Any, page: Page) -> None:
    page.keyboard.press("Control+2")
    page.keyboard.press("Control+i")
    message = page.get_by_label("Message to the agent")
    expect(message).to_be_focused()
    in_thread(use_tool, server, "open_panel", panel="composites")
    in_thread(use_tool, server, "open_panel", panel="components")
    tab = page.get_by_role("tab", name="Components", exact=True)
    expect(tab).to_have_attribute("aria-selected", "true")
    expect(message).to_be_focused()


def test_arrows_move_in_the_panel_on_the_left(server: Any, page: Page) -> None:
    keys = page.keyboard
    keys.press("Control+f")
    field = page.get_by_label("Find a component")
    expect(field).to_be_focused()
    keys.type("Munich")
    munich = listed(page, "Bus", "Munich")
    expect(munich).to_be_visible()
    for _ in range(30):
        keys.press("ArrowDown")
        if munich.evaluate("e => e === document.activeElement"):
            break
    expect(munich).to_be_focused()
    keys.press("Enter")
    eventually(page, lambda: server.session.selection, [MUNICH])

    # Like a click with Ctrl, and without a run.
    berlin = listed(page, "Bus", "Berlin")
    field.fill("Berlin")
    berlin.focus()
    keys.press("Control+Enter")
    both = [MUNICH, {"type": "Bus", "name": "Berlin"}]
    eventually(page, lambda: server.session.selection, both)
    assert server.session.run is None

    keys.press("Control+f")
    keys.press("Delete")
    expect(field).to_have_value("")
    assert server.session.selection == both
    fold = explorer(page).get_by_role("region", name="Line", exact=True)
    toggle = fold.locator(".toggle")
    toggle.focus()
    keys.press("ArrowRight")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    keys.press("ArrowLeft")
    expect(toggle).to_have_attribute("aria-expanded", "false")


def test_the_palette_runs_commands(server: Any, page: Page) -> None:
    keys = page.keyboard
    for key in ["k", "p", "Shift+p"]:
        keys.press(f"Control+{key}")
        expect(palette(page)).to_be_visible()
        keys.press(f"Control+{key}")
        expect(palette(page)).to_have_count(0)

    page.get_by_role("button", name="Find", exact=False).first.click()
    entries = palette(page).get_by_role("option")
    # There is nothing to undo or to cancel yet.
    expect(entries.filter(has_text="Undo")).to_have_count(0)
    expect(entries.filter(has_text="Input: Components")).to_contain_text("Ctrl+2")
    keys.type("solve")
    expect(entries.first).to_have_text("Solver")
    keys.press("Escape")
    expect(palette(page)).to_have_count(0)

    keys.press("Control+k")
    keys.type("compos")
    keys.press("Enter")
    tab = page.get_by_role("tab", name="Composites", exact=True)
    expect(tab).to_have_attribute("aria-selected", "true")
    expect(tab).to_be_focused()

    keys.press("Control+k")
    keys.type("nothing like this")
    expect(palette(page)).to_contain_text("Nothing fits")
    keys.press("Enter")
    expect(palette(page)).to_be_visible()
    keys.press("Escape")

    # Held a little longer, the keys do not close it again.
    keys.down("Control")
    keys.down("k")
    keys.down("k")
    keys.up("k")
    keys.up("Control")
    expect(palette(page)).to_be_visible()
    keys.press("Escape")

    keys.press("Control+Shift+Enter")
    expect(page.locator(".groups .new")).to_be_visible(timeout=60_000)
    assert server.session.results is not None


def test_the_palette_opens_again_at_once(page: Page) -> None:
    page.keyboard.press("Control+k")
    expect(palette(page)).to_be_visible()
    # Escape and the keys, with nothing between them, as in a page that is busy.
    page.evaluate(
        """() => {
            document.querySelector("dialog.palette").requestClose();
            const keys = { key: "k", ctrlKey: true, bubbles: true, cancelable: true };
            document.body.dispatchEvent(new KeyboardEvent("keydown", keys));
        }"""
    )
    page.wait_for_timeout(300)
    expect(palette(page)).to_be_visible()


def test_the_palette_finds_components(server: Any, page: Page) -> None:
    keys = page.keyboard
    keys.press("Control+k")
    keys.type("munich")
    expect(palette(page).get_by_role("option").first).to_contain_text("Munich")
    keys.press("Enter")
    eventually(page, lambda: server.session.selection, [MUNICH])
    keys.press("Control+k")
    keys.type("berlin load")
    keys.press("Control+Enter")
    load = {"type": "Load", "name": "Berlin load"}
    eventually(page, lambda: server.session.selection, [MUNICH, load])

    # In the table, it selects and stays there.
    keys.press("Control+2")
    keys.press("Control+k")
    keys.type("hamburg")
    keys.press("Enter")
    eventually(page, lambda: len(server.session.selection), 1)
    tab = page.get_by_role("tab", name="Components", exact=True)
    expect(tab).to_have_attribute("aria-selected", "true")


def test_saving_with_keys_takes_what_is_typed(server: Any, page: Page) -> None:
    page.keyboard.press("Control+Shift+s")
    dialog = page.get_by_role("dialog").filter(has_text="Save as")
    dialog.get_by_label("File name").fill("typed.nc")
    dialog.get_by_role("button", name="Save").click()
    eventually(page, lambda: server.session.dirty, False)

    page.keyboard.press("Control+2")
    page.get_by_label("Component type").select_option("Generator")
    cell = page.get_by_label("p_nom of Berlin lignite")
    cell.fill("12")
    state = server.session.state_id
    page.keyboard.press("Control+s")
    # The value is there before the network counts as changed.
    eventually(page, lambda: server.session.state_id != state, True)
    generators = server.session.network.generators
    assert generators.p_nom["Berlin lignite"] == 12
    # Before reading the file here, because two threads must not use NetCDF at once.
    eventually(page, lambda: server.session.dirty, False)
    saved = pypsa.Network(server.session.workspace / "typed.nc")
    assert saved.generators.p_nom["Berlin lignite"] == 12
    expect(cell).to_be_focused()


def test_keys_save_a_cell_once(server: Any, page: Page) -> None:
    page.keyboard.press("Control+2")
    page.get_by_label("Component type").select_option("Generator")
    page.get_by_label("name of Berlin lignite").fill("Berlin coal")
    page.keyboard.press("Control+k")
    expect(palette(page)).to_be_visible()
    renamed = page.get_by_label("name of Berlin coal")
    expect(renamed).to_have_count(1)
    page.wait_for_timeout(500)
    expect(page.get_by_role("alert")).to_have_count(0)


def test_a_command_to_add_goes_to_the_form(page: Page) -> None:
    page.keyboard.press("Control+2")
    page.get_by_label("Component type").select_option("Generator")
    cell = page.get_by_label("p_nom of Berlin lignite")
    value = cell.input_value()
    cell.focus()
    page.keyboard.press("Control+k")
    page.keyboard.type("add bus")
    page.keyboard.press("Enter")
    expect(new(page, "Bus").locator(":focus")).to_have_count(1)
    expect(cell).to_have_value(value)


def test_the_terminal_keeps_its_keys(page: Page) -> None:
    page.keyboard.press("Control+k")
    page.keyboard.type("terminal")
    page.keyboard.press("Enter")
    expect(page.locator(".xterm textarea")).to_be_focused()
    page.keyboard.press("Control+k")
    page.wait_for_timeout(300)
    expect(palette(page)).to_have_count(0)
    page.keyboard.press("Control+Shift+p")
    expect(palette(page)).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".xterm textarea")).to_be_focused()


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
    middle = box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.62
    page.mouse.move(*middle)
    expect(page.get_by_role("tooltip")).to_contain_text("Bus Frankfurt, Demand")
    page.mouse.click(*middle)
    frankfurt = [{"type": "Bus", "name": "Frankfurt"}]
    eventually(page, lambda: view.selection, frankfurt)
    # Only a page that knows what is selected clears it with the next click.
    chosen = page.locator('button.item[title="Frankfurt"]')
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


def test_import_shapes(server: Any, page: Page, tmp_path: Path) -> None:
    def half(name: str, south: float, north: float) -> dict[str, Any]:
        ring = [[5, south], [16, south], [16, north], [5, north], [5, south]]
        return {
            "type": "Feature",
            "properties": {"code": name[0], "name": name},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        }

    halves = [half("South", 47, 51.5), half("North", 51.5, 56)]
    file = tmp_path / "Two halves.geojson"
    file.write_text(json.dumps({"type": "FeatureCollection", "features": halves}))
    network = server.session.network
    draw_as(page, "Map")
    button = page.get_by_role("button", name="Shapes on the map")
    button.click()
    menu = page.get_by_role("group", name="Shapes on the map")
    # A new layer is drawn, also if others are hidden.
    menu.get_by_role("checkbox", name="zone").uncheck()
    with page.expect_file_chooser() as chooser:
        menu.get_by_role("button", name="Import").click()
    chooser.value.set_files(file)
    dialog = page.get_by_role("dialog", name="Import shapes")
    expect(dialog.get_by_label("Layer")).to_have_value("Two halves")
    stands_for = dialog.get_by_label("Each stands for")
    expect(stands_for.locator("option:checked")).to_have_text(
        f"The buses inside it ({len(network.buses)} of {len(network.buses)} buses)"
    )
    expect(dialog.get_by_label("Column of the buses")).to_have_value("two_halves")
    # The dialog says what is wrong, and stays.
    dialog.get_by_label("Column of the buses").fill("carrier")
    dialog.get_by_role("button", name="Import").click()
    expect(dialog.get_by_role("alert")).to_be_visible()
    dialog.get_by_label("Column of the buses").fill("half")
    dialog.get_by_role("button", name="Import").click()
    expect(dialog).to_be_hidden()
    assert server.session.network.buses.half["Munich"] == "South"
    drawn = {"layers": ["Two halves"], "colors": "layer"}
    eventually(page, lambda: server.session.view.get("shapes"), drawn)

    button.click()
    menu.get_by_role("button", name="Delete the layer Two halves").click()
    page.get_by_role("button", name="Confirm").click()
    eventually(page, lambda: len(server.session.network.shapes), 6)

    # What fits this network does not fit another one, which the agent shows meanwhile.
    button.click()
    with page.expect_file_chooser() as chooser:
        menu.get_by_role("button", name="Import").click()
    chooser.value.set_files(file)
    expect(dialog).to_be_visible()
    in_thread(use_tool, server, "new_network")
    expect(dialog).to_be_hidden()

    # Without any shapes, the button is still there. The palette has the import, too.
    button.click()
    expect(menu.get_by_text("GeoJSON")).to_be_visible()
    page.keyboard.press("Escape")
    # Early, because a key is faster than Playwright starts to watch for the dialog.
    choosers: list[Any] = []
    page.on("filechooser", choosers.append)
    page.keyboard.press("Control+k")
    expect(palette(page)).to_be_visible()
    page.keyboard.type("import shapes")
    expect(palette(page).get_by_role("option").first).to_contain_text("Import shapes")
    page.keyboard.press("Enter")
    eventually(page, lambda: len(choosers), 1)


def test_create_areas_around_the_buses(server: Any, page: Page) -> None:
    network = server.session.network
    north = ["Hamburg", "Berlin", "Hannover"]
    network.buses["country"] = ["N" if b in north else "" for b in network.buses.index]
    draw_as(page, "Map")
    button = page.get_by_role("button", name="Shapes on the map")
    button.click()
    menu = page.get_by_role("group", name="Shapes on the map")
    menu.get_by_role("checkbox", name="zone").uncheck()
    menu.get_by_role("button", name="Around the buses").click()
    dialog = page.get_by_role("dialog", name="Create areas")
    expect(dialog.get_by_label("Layer")).to_have_value("bus areas")
    dialog.get_by_label("Border").select_option("zone")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog).to_be_hidden()
    created = network.shapes[network.shapes["type"] == "bus areas"]
    assert set(created.idx) == {*network.buses.index[network.buses.carrier == "AC"]}
    # A new layer is drawn, also if others are hidden.
    drawn = {"layers": ["bus areas"], "colors": "layer"}
    eventually(page, lambda: server.session.view.get("shapes"), drawn)

    page.keyboard.press("Control+k")
    page.keyboard.type("areas around")
    page.keyboard.press("Enter")
    # The buses inside composites get no area.
    expect(dialog.get_by_label("Energy carrier")).to_be_hidden()
    dialog.get_by_label("One area for").select_option("country")
    expect(dialog.get_by_label("Layer")).to_have_value("country areas")
    # The dialog says what is wrong, and stays.
    dialog.get_by_label("Layer").fill(" ")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog.get_by_role("alert")).to_be_visible()
    dialog.get_by_label("Layer").fill("land")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog).to_be_hidden()
    created = server.session.network.shapes
    assert list(created[created["type"] == "land"].idx) == ["N"]

    # Who has no area is told.
    page.keyboard.press("Control+k")
    page.keyboard.type("areas around")
    page.keyboard.press("Enter")
    dialog.get_by_label("Border").select_option("land")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog).to_contain_text("Without an area: Cologne, Frankfurt, Munich.")
    expect(dialog.get_by_role("button", name="Close")).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()


def test_open_a_preset(page: Page, server: Any, site: Any) -> None:
    site.go_on.clear()
    page.keyboard.press("Control+k")
    page.keyboard.type("Open a preset")
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog").filter(has_text="Or start with a preset")
    dialog.get_by_role("button", name="Open SciGRID, German grid").click()
    cancel = dialog.get_by_role("button", name="Cancel the download of SciGRID")
    cancel.click()
    site.go_on.set()
    expect(cancel).to_have_count(0)
    expect(dialog.get_by_role("alert")).to_have_count(0)

    # It goes on while the dialog is closed, and then shows the network.
    site.go_on.clear()
    dialog.get_by_role("button", name="Open SciGRID, German grid").click()
    expect(cancel).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    expect(page.locator("header > .incoming")).to_be_visible()
    # Another dialog stays open.
    page.get_by_role("button", name="Save as").click()
    save = page.get_by_role("dialog").filter(has_text="File name")
    site.go_on.set()
    expect(page.locator("header > strong")).to_have_text("SciGRID, German grid")
    expect(save).to_be_visible()
    save.get_by_role("button", name="Cancel").click()
    expect(page.locator("header > strong")).to_have_text("SciGRID, German grid")

    page.get_by_role("button", name="New", exact=True).click()
    dialog.get_by_role("button", name="Open SciGRID, German grid").click()
    expect(dialog).to_be_hidden()
    page.get_by_role("button", name="New", exact=True).click()
    dialog.get_by_role("button", name="Delete the download of SciGRID").click()
    expect(dialog.get_by_text("downloaded")).to_have_count(0)
    dialog.get_by_role("button", name="Open Six German cities").click()
    expect(page.locator("header > strong")).to_have_text("Six German cities")
