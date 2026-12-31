"""Select groups, composites and components together, by hand and as the agent."""

import os
import re
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from gui_parts import (
    draw_as,
    eventually,
    fold_of,
    in_thread,
    listed,
    menu_of,
    schematic,
    scope,
    show_list,
    title,
    use_tool,
)
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e
CTRL: Any = ["ControlOrMeta"]
WIND = {"group": "carrier", "label": "wind"}
SOLAR = {"group": "carrier", "label": "solar"}


def label(page: Page, group: str, name: str) -> Any:
    fold = fold_of(page, group)
    return fold.get_by_role("button", name=name, exact=True)


def items(page: Page) -> Any:
    return page.get_by_role("list", name="Selected items").locator(".chip")


def snap(page: Page, name: str) -> None:
    if folder := os.environ.get("SHOTS"):
        page.wait_for_timeout(700)
        page.screenshot(path=Path(folder) / f"{name}.png")


def test_groups_and_components_are_picked_together(server: Any, page: Page) -> None:
    session = server.session
    wind, solar = (label(page, "Technology", name) for name in ("wind", "solar"))
    # Fast clicks, without waiting for an answer.
    wind.click()
    solar.click(modifiers=CTRL)
    gas = listed(page, "Generator", "Munich gas")
    gas.click(modifiers=CTRL)
    expect(title(page)).to_have_text("wind, solar and Munich gas")
    expect(gas).to_have_attribute("aria-pressed", "true")
    show_list(page, "Groups")
    for one in (wind, solar):
        expect(one).to_have_attribute("aria-pressed", "true")
    assert session.chosen["selected_groups"] == [WIND, SOLAR]
    snap(page, "1-mix")

    solar.click(modifiers=CTRL)
    expect(solar).to_have_attribute("aria-pressed", "false")
    expect(title(page)).to_have_text("wind and Munich gas")
    menu = menu_of(page)
    expect(items(page)).to_contain_text(["wind", "G Munich gas"])
    menu.get_by_role("button", name="Take wind out").click()
    expect(title(page)).to_have_text("Munich gas")
    expect(menu).to_be_focused()
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)

    # A composite is one item, and the whole of it goes away again.
    storage = listed(page, "hydrogen_storage", "Hamburg storage")
    storage.click(modifiers=CTRL)
    expect(title(page)).to_have_text("Hamburg storage and Munich gas")
    storage.click(modifiers=CTRL)
    eventually(page, lambda: len(session.selection), 1)


def test_one_component_leaves_a_group(server: Any, page: Page) -> None:
    label(page, "Technology", "gas").click()
    listed(page, "Generator", "Munich gas").click(modifiers=CTRL)
    expect(title(page)).to_have_text("Frankfurt gas")
    expect(label(page, "Technology", "gas")).to_have_attribute("aria-pressed", "false")


def test_clearing(server: Any, page: Page) -> None:
    session = server.session
    label(page, "Technology", "gas").click()
    eventually(page, lambda: len(session.selection), 2)
    pane = schematic(page).locator(".react-flow__pane")
    corner: Any = {"x": 5, "y": 300}
    pane.click(position=corner, modifiers=CTRL)
    page.wait_for_timeout(300)
    assert len(session.selection) == 2
    pane.click(position=corner)
    eventually(page, lambda: session.selection, [])
    label(page, "Technology", "gas").click()
    expect(title(page)).to_have_text("gas")
    page.keyboard.press("Escape")
    eventually(page, lambda: session.selection, [])
    label(page, "Technology", "gas").click()
    page.get_by_role("button", name="Show the whole network").click()
    eventually(page, lambda: session.selection, [])


def test_rows_of_the_table_are_selected(server: Any, page: Page) -> None:
    session = server.session

    def chosen() -> list[str]:
        return sorted(ref["name"] for ref in session.selection)

    label(page, "Technology", "gas").click()
    menu_of(page).get_by_role("button", name="Edit in the table").click()
    table = page.get_by_role("table", name="generators")
    rows = table.locator('.grid-row[data-selected="true"]')
    expect(rows).to_have_count(2)
    # Ctrl+click works in a cell, and does not start to edit it.
    cell = table.get_by_label("p_nom of Hamburg wind")
    cell.click(modifiers=CTRL)
    expect(rows).to_have_count(3)
    expect(cell).not_to_be_focused()
    snap(page, "2-table")
    cell.click(modifiers=CTRL)
    expect(rows).to_have_count(2)

    names = table.locator('.grid-row input[aria-label^="name of"]')
    order = [names.nth(i).input_value() for i in range(4)]
    table.get_by_role("button", name=f"Select {order[0]}", exact=True).click()
    eventually(page, chosen, order[:1])
    last = table.get_by_role("button", name=f"Select {order[2]}", exact=True)
    last.click(modifiers=["Shift"])
    eventually(page, chosen, sorted(order[:3]))
    # A plain click still edits.
    cell.click()
    expect(cell).to_be_focused()
    page.keyboard.press("Escape")
    assert chosen() == sorted(order[:3])
    # All selected rows are deleted together, after a question.
    page.get_by_role("button", name="Delete the selected 3").click()
    dialog = page.get_by_role("dialog", name="Confirmation")
    dialog.get_by_role("button", name="Confirm").click()
    expect(names).to_have_count(3)


def test_results_name_the_items_and_the_agent_does_the_same(
    server: Any, page: Page
) -> None:
    session = server.session
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    assert session.run.status == "solved"
    lignite = {"group": "carrier", "label": "lignite"}
    in_thread(use_tool, server, "select", groups=[WIND, SOLAR])
    in_thread(use_tool, server, "select", groups=[lignite], mode="add")
    expect(title(page)).to_have_text("wind, solar and lignite")
    page.get_by_role("tab", name="Analyze").click()
    page.get_by_role("tab", name="Statistics").click()
    note = scope(page)
    expect(note).to_contain_text("wind, solar and lignite")
    snap(page, "3-statistics")
    in_thread(use_tool, server, "select", groups=[SOLAR], mode="remove")
    expect(note).to_contain_text("wind and lignite")

    page.get_by_role("tab", name="Overview").click()
    expect(page.get_by_text("wind and lignite").first).to_be_visible()
    snap(page, "4-overview")
    draw_as(page, "Map")
    in_thread(use_tool, server, "select")
    expect(title(page)).to_have_text("Whole network")


def test_a_click_on_an_outdated_chart_keeps_the_selection(
    server: Any, page: Page
) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="net_balance")
    area = page.get_by_role("region", name="Statistics")
    solar = area.get_by_role("figure").get_by_role("button").filter(has_text="solar")
    listed(page, "Generator", "Munich solar").click()
    expect(scope(page)).to_contain_text("Munich solar")
    expect(solar).to_be_visible()

    # The chart still shows solar when something else is selected.
    held: list[Any] = []
    page.route("**/get_analysis", held.append)
    listed(page, "Generator", "Munich gas").click()
    expect(scope(page)).to_contain_text("Munich gas")
    with page.expect_response("**/find_result_components") as found:
        solar.locator(".bars-name").click()
    assert found.value.json() == []
    page.wait_for_timeout(300)
    assert [ref["name"] for ref in server.session.selection] == ["Munich gas"]
    for route in held:
        route.continue_()
    page.unroute("**/get_analysis")
    expect(solar).to_have_count(0)


def test_a_second_click_on_the_left_selects_nothing(server: Any, page: Page) -> None:
    session = server.session
    gas = ("Generator", "Munich gas")
    electricity = ("Energy carrier", "AC")
    for group, name in (electricity, ("Technology", "wind"), gas):
        one = label(page, group, name) if group != "Generator" else listed(page, *gas)
        one.click()
        expect(one).to_have_attribute("aria-pressed", "true")
        one.click()
        expect(one).to_have_attribute("aria-pressed", "false")
        assert session.selection == []
        # A double-click counts as one.
        one.click()
        expect(one).to_have_attribute("aria-pressed", "true")
        one.dispatch_event("click", {"detail": 2})
        page.wait_for_timeout(300)
        assert session.selection

    # With more than that selected, the click selects only this.
    label(page, *electricity).click(modifiers=CTRL)
    expect(title(page)).to_have_text("AC and Munich gas")
    listed(page, *gas).click()
    expect(label(page, *electricity)).to_have_attribute("aria-pressed", "false")
    assert [ref["name"] for ref in session.selection] == ["Munich gas"]


def test_a_composite_picked_by_its_parts_is_unselected(server: Any, page: Page) -> None:
    session = server.session
    button = label(page, "hydrogen_storage", "Hamburg storage")
    label(page, "hydrogen_storage", "hydrogen_storage 1").click()
    button.click()
    expect(button).to_have_attribute("aria-pressed", "true")
    in_thread(use_tool, server, "select", components=session.selection)
    assert session.chosen["selected_groups"] == []
    expect(button).to_have_attribute("aria-pressed", "true")
    button.click()
    expect(button).to_have_attribute("aria-pressed", "false")
    assert session.selection == []


@pytest.mark.parametrize("late", ["answer", "news"])
def test_fast_clicks_do_not_unselect(server: Any, page: Page, late: str) -> None:
    if late == "news":

        def pass_on(socket: Any) -> None:
            upstream = socket.connect_to_server()

            def later(message: Any) -> None:
                page.wait_for_timeout(400)
                socket.send(message)

            upstream.on_message(later)

        page.route_web_socket(re.compile("/ws/events"), pass_on)
        page.reload()
    else:

        def answer(route: Any) -> None:
            page.wait_for_timeout(300)
            route.continue_()

        page.route("**/select", answer)
    gas = listed(page, "Generator", "Munich gas")
    gas.click()
    expect(gas).to_have_attribute("aria-pressed", "true")
    label(page, "Technology", "wind").click()
    show_list(page, "Components")
    gas.click()
    page.wait_for_timeout(1500)
    assert [ref["name"] for ref in server.session.selection] == ["Munich gas"]
    expect(gas).to_have_attribute("aria-pressed", "true")


def test_a_second_click_shows_the_whole_network_again(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply")
    note = scope(page)
    hydrogen = label(page, "Energy carrier", "hydrogen")
    hydrogen.click()
    expect(note).to_contain_text("hydrogen")
    hydrogen.click()
    expect(note).to_contain_text("Whole network")


def test_statistics_follow_a_composite_type(server: Any, page: Page) -> None:
    values = {"bus": "Munich", "min_hours": 20}
    new = {"type": "hydrogen_storage", "name": "South storage", "values": values}
    in_thread(use_tool, server, "edit_composite", **new)
    page.get_by_role("tab", name="Statistics").click()
    area = page.get_by_role("region", name="Statistics of the inputs")
    area.get_by_role("button", name="Cost of installed capacity").click()

    kind = label(page, "Composite type", "hydrogen_storage")
    kind.click()
    expect(kind).to_have_attribute("aria-pressed", "true")
    note = scope(page)
    expect(note).to_contain_text("hydrogen_storage")
    # Several composites are compared with each other.
    by = area.get_by_label("Group by")
    expect(by).to_have_value("composite")
    snap(page, "type-in-statistics")

    # It opens to its composites, and each can be taken out.
    page.get_by_role("button", name="What is in hydrogen_storage").click()
    south = label(page, "Composite type", "South storage")
    expect(south).to_have_attribute("aria-pressed", "true")
    south.click(modifiers=CTRL)
    expect(note).to_contain_text("Hamburg storage")
    expect(by).to_have_value("carrier")
    chosen = [{"group": "composite", "label": "Hamburg storage"}]
    eventually(page, lambda: server.session.chosen["selected_groups"], chosen)

    # The agent does the same.
    group = {"group": "composite_type", "label": "hydrogen_storage"}
    in_thread(use_tool, server, "select", groups=[group])
    expect(kind).to_have_attribute("aria-pressed", "true")
    expect(by).to_have_value("composite")

    # What it shows goes on to follow the selection.
    show = partial(in_thread, use_tool, server, "show_statistics")
    show(metric="installed_cost", components=[])
    expect(by).to_have_value("carrier")
    kind.click()
    expect(by).to_have_value("composite")

    # A filter keeps the type, also where composites have no common value.
    page.keyboard.press("Escape")
    area.get_by_role("button", name="Filter").click()
    area.get_by_role("group", name="Composite type").get_by_role("checkbox").check()
    page.keyboard.press("Escape")
    area.get_by_role("button", name="Installed capacity", exact=True).click()
    where = {"composite_type": ["hydrogen_storage"]}
    eventually(page, lambda: server.session.view["statistics"]["where"], where)
    expect(area.get_by_role("button", name="Filter (1)")).to_be_visible()
