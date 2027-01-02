"""The light and the dark look of the page."""

from functools import partial
from pathlib import Path
from typing import Any

import pytest
from gui_parts import draw_as, eventually, in_thread, schematic, use_tool
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def background(page: Page) -> str:
    return str(page.evaluate("getComputedStyle(document.documentElement).background"))


def choose(page: Page, name: str) -> None:
    page.get_by_role("button", name="Theme:").click()
    themes = page.get_by_role("group", name="Theme")
    themes.get_by_role("button", name=name).click()
    expect(themes).to_be_hidden()


def test_the_page_can_be_dark_or_follow_the_system(server: Any, page: Page) -> None:
    told = lambda: server.session.view["theme"]  # noqa: E731
    root = page.locator("html")
    line = schematic(page).locator(".react-flow__edge-path").first
    stroke = lambda: line.evaluate("e => getComputedStyle(e).stroke")  # noqa: E731

    # At first it follows the system.
    expect(root).to_have_attribute("data-theme", "light")
    eventually(page, told, {"chosen": "system", "is_dark": False})
    light = background(page)
    page.emulate_media(color_scheme="dark")
    expect(root).to_have_attribute("data-theme", "dark")
    eventually(page, told, {"chosen": "system", "is_dark": True})
    assert background(page) != light

    choose(page, "Light")
    expect(root).to_have_attribute("data-theme", "light")
    assert background(page) == light
    page.emulate_media(color_scheme="light")
    choose(page, "Dark")
    expect(root).to_have_attribute("data-theme", "dark")

    # It stays, and is there before the app itself has loaded.
    page.route("**/assets/*.js", lambda route: route.abort())
    page.reload()
    expect(root).to_have_attribute("data-theme", "dark")
    page.unroute("**/assets/*.js")
    page.reload()
    draw_as(page, "Schematic")
    expect(root).to_have_attribute("data-theme", "dark")
    expect(page.get_by_role("button", name="Theme: Dark")).to_be_visible()

    # The agent does the same.
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_overview", drawing="schematic")
    dark = stroke()
    show("set_theme", theme="light")
    expect(root).to_have_attribute("data-theme", "light")
    eventually(page, told, {"chosen": "light", "is_dark": False})
    # The colours that the drawing calculates change as well.
    eventually(page, lambda: stroke() != dark, True)
    show("set_theme", theme="system")
    eventually(page, told, {"chosen": "system", "is_dark": False})


def test_the_map_has_a_dark_background(server: Any, page: Page) -> None:
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    draw_as(page, "Map")
    has = lambda style: any(url.endswith(f"/styles/{style}") for url in asked)  # noqa: E731
    eventually(page, lambda: has("positron"), True)
    assert not has("dark")
    choose(page, "Dark")
    eventually(page, lambda: has("dark"), True)


def test_colours_that_are_no_plain_ones_fit_the_page(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    choose(page, "Dark")
    # A bar without a split has the accent of the page, which is a variable.
    show("show_statistics", metric="installed_capacity", group_by="bus")
    bar = page.locator(".bars .piece").first
    expect(bar).to_have_css("background-color", "rgb(228, 226, 216)")

    # What scrolls below the names of a table must not shine through.
    show("show_table", type="Generator")
    row = page.get_by_role("row", name="Munich solar")
    row.hover()
    name = row.locator(":scope > *").first
    color = str(name.evaluate("e => getComputedStyle(e).backgroundColor"))
    assert "/" not in color and "rgba" not in color


def test_the_file_of_a_report_is_light(server: Any, page: Page, tmp_path: Path) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("start_report", template="summary")
    chart = {"kind": "chart", "title": "Supply", "metric": "supply"}
    show("edit_report", add=[chart])
    show("open_panel", panel="report")
    expect(page.get_by_role("region", name="Supply", exact=True)).to_be_visible()
    page.wait_for_timeout(1000)

    def export(name: str) -> str:
        with page.expect_download() as download:
            show("export_report", format="html")
        download.value.save_as(tmp_path / name)
        return (tmp_path / name).read_text()

    light = export("light.html")
    choose(page, "Dark")
    assert export("dark.html") == light
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")


def test_the_browser_asks_for_the_page_again_after_an_update(
    server: Any, page: Page
) -> None:
    for path in ("/", "/theme.js"):
        answer = page.request.get(server.url + path)
        assert answer.headers["cache-control"] == "no-cache"
        same = {"If-None-Match": answer.headers["etag"]}
        assert page.request.get(server.url + path, headers=same).status == 304
