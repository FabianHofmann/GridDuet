"""Composites."""

from functools import partial
from typing import Any

import pytest
from gui_parts import (
    add,
    eventually,
    explorer,
    in_thread,
    listed,
    menu_of,
    schematic,
    show_list,
    title,
    use_tool,
)
from playwright.sync_api import Page, expect

from gridduet.core import registry

pytestmark = pytest.mark.e2e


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


def test_a_composite_from_the_example(server: Any, page: Page) -> None:
    show_list(page, "Components")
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
    page.keyboard.press("Control+4")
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
