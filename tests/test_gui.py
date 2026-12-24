import asyncio
import os
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pypsa
import pytest
from playwright.sync_api import Page, expect, sync_playwright

from pypsa_gui.transport.server import FRONTEND

pytestmark = pytest.mark.e2e
expect.set_options(timeout=20_000)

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
        expect(schematic(page).get_by_text("Berlin", exact=True)).to_be_visible()
        yield page
        browser.close()
        assert not problems


def schematic(page: Page) -> Any:
    return page.get_by_role("region", name="Schematic")


def explorer(page: Page) -> Any:
    return page.get_by_role("navigation", name="Components")


def use_tool(server: Any, name: str, **arguments: Any) -> None:
    async def run() -> None:
        async with server.agent() as agent:
            await agent.call_tool(name, arguments)

    asyncio.run(run())


def in_thread(function: Any, *args: Any, **kwargs: Any) -> None:
    with ThreadPoolExecutor(1) as pool:
        pool.submit(function, *args, **kwargs).result()


def test_change_via_mcp_appears_in_the_open_gui(server: Any, page: Page) -> None:
    expect(page.get_by_text("Bremen")).to_have_count(0)
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    expect(explorer(page).get_by_role("button", name="Bremen")).to_be_visible()
    expect(schematic(page).get_by_text("Bremen", exact=True)).to_be_visible()
    row = page.get_by_role("row", name="Create Bus 'Bremen'")
    expect(row).to_contain_text("Agent")


def test_agent_and_human_share_the_selection(server: Any, page: Page) -> None:
    ref = {"type": "Bus", "name": "Munich"}
    in_thread(use_tool, server, "select", components=[ref])
    bus = explorer(page).get_by_role("button", name="Munich", exact=True)
    expect(bus).to_have_attribute("aria-pressed", "true")
    expect(schematic(page).locator(".busbar", has_text="Munich")).to_have_attribute(
        "data-selected", "true"
    )
    schematic(page).get_by_role("button", name="Berlin lignite").click()
    expect(page.get_by_role("heading", name="Generator Berlin lignite")).to_be_visible()
    assert server.session.selection == [{"type": "Generator", "name": "Berlin lignite"}]


def test_agent_deletion_waits_for_the_human(server: Any, page: Page) -> None:
    ref = {"type": "Load", "name": "Berlin load"}
    load = explorer(page).get_by_role("button", name="Berlin load")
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
    page.get_by_role("button", name="Add Load").click()
    form = page.get_by_role("complementary", name="Inspector")
    form.get_by_label("name").fill("Station")
    form.get_by_label("bus", exact=True).select_option("Berlin")
    form.get_by_label("p_set").fill("12.5")
    form.get_by_role("button", name="Create").click()
    expect(page.get_by_role("heading", name="Load Station")).to_be_visible()
    assert server.session.network.loads.at["Station", "p_set"] == 12.5

    form.get_by_label("p_set").fill("many")
    form.get_by_role("button", name="Apply").click()
    expect(page.get_by_role("alert")).to_contain_text("needs a number")
    form.get_by_label("p_set").fill("20")
    form.get_by_role("button", name="Apply").click()
    expect(page.get_by_role("row", name="Edit Load 'Station'")).to_have_count(2)
    page.get_by_role("button", name="Undo").click()
    expect(form.get_by_label("p_set")).to_have_value("12.5")

    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_label("File name").fill("mine")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_role("banner")).not_to_contain_text("unsaved changes")
    assert (server.session.workspace / "mine.nc").is_file()


def test_click_on_the_map_selects(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "new_network")
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    expect(explorer(page).get_by_role("button", name="Bremen")).to_be_visible()
    page.get_by_role("tab", name="Map").click()
    area = page.get_by_role("region", name="Map").first
    expect(area.locator("canvas")).to_have_count(2)
    bus = explorer(page).get_by_role("button", name="Bremen")

    page.wait_for_timeout(500)
    area.locator(".map").click()
    expect(bus).to_have_attribute("aria-pressed", "true")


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
    expect(page.get_by_role("heading", name="Bus bus 399")).to_be_visible()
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
    form = page.get_by_role("complementary", name="Inspector")
    expect(form.get_by_role("heading", name="10 selected")).to_be_visible()
    form.get_by_role("button", name="wind 3").click()
    expect(form.get_by_role("heading", name="Generator wind 3")).to_be_visible()

    # Both links can be reached, although they connect the same buses.
    for name in ["up", "down"]:
        branch = schematic(page).get_by_role("group", name=f"Link {name}")
        box = branch.locator(".react-flow__edge-path").bounding_box()
        middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.click(*middle)
        expect(form.get_by_role("heading", name=f"Link {name}")).to_be_visible()


def test_buses_in_metres_do_not_break_the_map(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "new_network")
    metres = {"type": "Bus", "name": "Far", "values": {"x": 500100, "y": 5.9e6}}
    in_thread(use_tool, server, "create_components", components=[metres])
    area = page.get_by_role("region", name="Map").first
    expect(area).to_contain_text("no coordinates in degrees")
    explorer(page).get_by_role("button", name="Far").click()
    expect(page.get_by_role("heading", name="Bus Far")).to_be_visible()
    expect(area.locator("canvas").first).to_be_visible()


def test_optimize_and_explain_the_results(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Optimize").click()
    expect(page.get_by_role("status")).to_contain_text("Solved", timeout=60_000)

    page.get_by_role("tab", name="Results").click()
    expect(page.get_by_text("Total cost")).to_be_visible()
    page.get_by_role("row", name="gas Generator").get_by_role("button").click()
    expect(page.get_by_role("heading", name="2 selected")).to_be_visible()

    page.get_by_role("tab", name="Details").click()
    page.get_by_role("row", name="Munich battery").get_by_role("button").click()
    expect(page.get_by_role("img", name="Stored energy")).to_be_visible()

    page.get_by_role("tab", name="Dispatch").click()
    chart = page.get_by_role("img", name="Supply and demand")
    expect(chart.locator(".area").first).to_be_visible()
    explorer(page).get_by_role("button", name="Hannover", exact=True).click()
    page.get_by_label("Only Hannover").check()
    expect(page.get_by_role("cell", name="Net import")).to_be_visible()


def test_the_time_slider_moves_all_views(server: Any, page: Page) -> None:
    expect(page.get_by_role("slider", name="Snapshot")).to_have_count(0)
    page.get_by_role("button", name="Optimize").click()
    slider = page.get_by_role("slider", name="Snapshot")
    expect(slider).to_have_attribute("aria-valuetext", "Whole period", timeout=60_000)
    # Lines get their direction from the flow, so they have none before.
    line = schematic(page).get_by_role("group", name="Line Berlin-Munich")
    ends = line.locator("[marker-start], [marker-end]")
    expect(ends).to_have_count(0)

    slider.fill("14")
    expect(slider).to_have_attribute("aria-valuetext", re.compile("14:00"))
    expect(ends).to_have_count(1)
    page.get_by_role("tab", name="Dispatch").click()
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
    page.get_by_role("tab", name="Dispatch").click()
    page.get_by_label("Kind of bus").select_option("heat")
    expect(page.get_by_role("cell", name="boiler")).to_be_visible()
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
    page.get_by_role("tab", name="Results").click()
    expect(page.get_by_text("with whole units")).to_be_visible()
    expect(page.get_by_role("row", name="coal Generator")).to_be_visible()


def test_terminal_runs_in_the_gui(page: Page) -> None:
    page.get_by_role("tab", name="Terminal").click()
    expect(page.locator(".xterm-rows")).to_contain_text(re.compile(r"[#$]"))
    page.keyboard.type("echo $((6*7))\n")
    expect(page.locator(".xterm-rows")).to_contain_text("42")
