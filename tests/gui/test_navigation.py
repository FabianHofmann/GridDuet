"""The panel on the left, and the line that says what each view shows."""

from functools import partial
from typing import Any

import pytest
from gui_parts import (
    MUNICH,
    eventually,
    explorer,
    fold_of,
    in_thread,
    listed,
    new,
    palette,
    scope,
    show_list,
    use_tool,
)
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def left(server: Any) -> Any:
    return server.session.view.get("left")


def test_the_panel_on_the_left_folds(server: Any, page: Page) -> None:
    strip = page.get_by_role("toolbar", name="Panel on the left")
    expect(explorer(page)).to_be_visible()
    page.get_by_role("button", name="Fold the panel on the left").click()
    expect(explorer(page)).to_be_hidden()
    expect(strip).to_be_visible()
    # It stays like that in this browser.
    page.reload()
    expect(strip).to_be_visible()

    # What its commands open does not need the panel.
    for command, dialog in [
        ("Add group", "New group"),
        ("Scenarios and investment", "Scenarios and periods"),
    ]:
        page.keyboard.press("Control+k")
        palette(page).get_by_role("combobox").fill(command)
        page.keyboard.press("Enter")
        expect(page.get_by_role("dialog", name=dialog)).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)

    strip.get_by_role("button", name="Cases").click()
    expect(page.locator(".networks .network")).to_be_focused()
    page.keyboard.press("Control+b")
    expect(strip).to_be_visible()
    strip.get_by_role("button", name="Network").click()
    expect(
        explorer(page).get_by_role("button", name="Groups", exact=True)
    ).to_be_focused()
    page.keyboard.press("Control+b")
    page.keyboard.press("Control+f")
    expect(page.get_by_label("Find a component")).to_be_focused()


def test_the_agent_uses_the_panel_on_the_left(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server, "open_panel")
    show(panel="component_lists")
    expect(fold_of(page, "Bus")).to_be_visible()
    wanted = {"list": "component_lists", "size": "normal"}
    eventually(page, lambda: left(server), wanted)
    show(panel="cases", size="folded")
    expect(explorer(page)).to_be_hidden()
    eventually(page, lambda: left(server), wanted | {"size": "folded"})
    show(panel="groups")
    expect(fold_of(page, "Technology")).to_be_visible()
    expect(explorer(page).get_by_role("region", name="Bus")).to_have_count(0)


def test_one_list_at_a_time_but_find_looks_in_both(page: Page) -> None:
    lists = explorer(page).get_by_role("group", name="Lists")
    expect(explorer(page).get_by_role("region", name="Bus")).to_have_count(0)
    page.get_by_label("Find a component").fill("lignite")
    for region in ("Groups", "Components"):
        expect(
            explorer(page).get_by_role("region", name=region, exact=True)
        ).to_be_visible()
    explorer(page).get_by_role("button", name="Berlin lignite").click()
    page.get_by_label("Find a component").fill("")
    # Something is selected in the list that is not shown.
    mark = lists.get_by_role("img", name="has the selection")
    expect(mark).to_be_visible()
    show_list(page, "Components")
    expect(mark).to_have_count(0)


def test_each_view_says_what_it_shows(server: Any, page: Page) -> None:
    line = scope(page)
    everything = line.get_by_role("button", name="Show the whole network")
    expect(line).to_contain_text("Six German cities")
    expect(line).to_contain_text("Whole network")
    in_thread(use_tool, server, "select", components=[MUNICH])
    for tab in ("Overview", "Statistics"):
        page.get_by_role("tab", name=tab, exact=True).click()
        expect(line).to_contain_text("Munich")
    # These are about all of it, and the selection stays.
    for tab in ("Components", "Composites", "Optimization"):
        page.get_by_role("tab", name=tab, exact=True).click()
        expect(line).to_contain_text("Whole network")
    expect(line).to_contain_text("always about the whole network")
    assert server.session.selection == [MUNICH]
    page.get_by_role("tab", name="Overview").click()
    everything.click()
    expect(line).to_contain_text("Whole network")
    eventually(page, lambda: server.session.selection, [])

    # Only the statistics compare, and the others say so.
    in_thread(use_tool, server, "duplicate_network", name="Copy")
    ids = [network["id"] for network in server.session.summary(0)["networks"]]
    in_thread(use_tool, server, "show_cases", networks=ids)
    line.get_by_role("button", name="Compare the cases").click()
    tab = page.get_by_role("tab", name="Statistics")
    expect(tab).to_have_attribute("aria-selected", "true")
    expect(line).to_contain_text("Six German cities, Copy")


def test_the_table_follows_the_lists(page: Page) -> None:
    page.get_by_role("tab", name="Components", exact=True).click()
    kind = page.get_by_label("Component type")
    expect(kind).to_have_value("Line")
    fold_of(page, "Generator").locator(".toggle").click()
    expect(kind).to_have_value("Generator")
    listed(page, "Load", "Munich load").click()
    expect(kind).to_have_value("Load")


def test_a_limit_for_co2_is_easy_to_find(server: Any, page: Page) -> None:
    page.keyboard.press("Control+k")
    palette(page).get_by_role("combobox").fill("emission")
    page.keyboard.press("Enter")
    form = new(page, "GlobalConstraint")
    expect(form.get_by_label("name")).to_have_value("CO2 limit")
    form.get_by_label("constant").fill("5000")
    form.get_by_role("button", name="Create").click()
    limits = lambda: server.session.network.global_constraints  # noqa: E731
    eventually(page, lambda: list(limits().index), ["CO2 limit"])
    row = limits().loc["CO2 limit"]
    assert (row.sense, row.constant, row.carrier_attribute) == (
        "<=",
        5000,
        "co2_emissions",
    )

    page.get_by_role("tab", name="Optimization").click()
    entry = page.get_by_role("region", name="Limits").get_by_role(
        "button", name="CO2 limit"
    )
    expect(entry).to_contain_text("5,000")
    entry.click()
    expect(page.get_by_label("Component type")).to_have_value("GlobalConstraint")


def test_the_menu_to_add_fits_into_a_low_window(page: Page) -> None:
    page.set_viewport_size({"width": 1280, "height": 600})
    show_list(page, "Components")
    explorer(page).get_by_role("button", name="Add to the components").click()
    last = page.locator(".menu-list button").last
    last.scroll_into_view_if_needed()
    expect(last).to_be_in_viewport(ratio=1)
    last.click()
    expect(page.get_by_role("dialog")).to_be_visible()
