"""Groups in the panel on the left."""

from typing import Any

import pytest
from gui_parts import (
    draw_as,
    eventually,
    explorer,
    fold_of,
    in_thread,
    listed,
    menu_of,
    show_list,
    title,
    use_tool,
)
from playwright.sync_api import Page, expect

from gridduet.core import registry

pytestmark = pytest.mark.e2e


ATTACHED = ("Bus", "Line", "Generator", "Load", "Store")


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

    show_list(page, "Groups")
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

    region = fold_of(page, "region")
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

    tree = fold_of(page, "Energy carrier")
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
    region = fold_of(page, "region")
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


def test_energy_carriers_are_combined(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "edit_group", name="sector", labels={"power": {}})
    tree = explorer(page).get_by_role("region", name="Energy carrier")
    tree.get_by_role("button", name="AC", exact=True).click()
    power = listed(page, "sector", "power")
    power.hover()
    page.get_by_role("button", name="Put the selection into power").click()
    n = server.session.network
    eventually(page, lambda: "sector" in n.buses, True)
    assert set(n.buses.sector[n.buses.carrier == "AC"]) == {"power"}
    # The electrolyser follows its buses, and only one of them is in the label.
    assert "sector" not in n.links
    page.get_by_role("button", name="Take the selection out").click()

    def labels() -> set[str]:
        # The app replaces the column, so it is not there for a moment.
        return set(server.session.network.buses.get("sector", ()))

    eventually(page, lambda: labels(), {""})
    # The agent does the same with one call.
    carriers = {"power": ["AC"]}
    in_thread(use_tool, server, "edit_group", name="sector", energy_carriers=carriers)
    eventually(page, lambda: "power" in labels(), True)
