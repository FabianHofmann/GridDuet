import asyncio
import os
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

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


def test_optimize_and_show_results(page: Page) -> None:
    page.get_by_role("button", name="Optimize").click()
    expect(page.get_by_role("status")).to_contain_text("Solved", timeout=60_000)
    page.get_by_role("tab", name="Results").click()
    page.get_by_role("row", name="Munich battery").get_by_role("button").click()
    expect(page.get_by_role("img", name="Stored energy")).to_be_visible()


def test_terminal_runs_in_the_gui(page: Page) -> None:
    page.get_by_role("tab", name="Terminal").click()
    expect(page.locator(".xterm-rows")).to_contain_text(re.compile(r"[#$]"))
    page.keyboard.type("echo $((6*7))\n")
    expect(page.locator(".xterm-rows")).to_contain_text("42")
