"""The table of the components, and their time series."""

import os
import re
from functools import partial
from typing import Any

import pytest
from gui_parts import (
    MUNICH,
    draw_as,
    eventually,
    in_thread,
    large_network,
    listed,
    map_view,
    schematic,
    title,
    use_tool,
)
from playwright.sync_api import Page, Route, expect

from gridduet.core import registry

pytestmark = pytest.mark.e2e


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

    # What the server refuses stays to correct it, and Escape brings the old value back.
    cell = table.get_by_label("bus of Munich gas")
    cell.fill("Atlantis")
    cell.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("Atlantis")
    expect(cell).to_have_value("Atlantis")
    cell.press("Escape")
    expect(cell).to_have_value("Munich")


def test_the_table_protects_what_is_there(server: Any, page: Page) -> None:
    berlin = listed(page, "Load", "Berlin load")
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
    expect(berlin).to_have_attribute("aria-pressed", "true")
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


def test_the_table_has_the_headings_of_the_panel(page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    types = page.get_by_label("Component type")
    expect(types.locator("optgroup[label=Components] option").first).to_have_text(
        "Bus (7)"
    )
    groups = types.locator("optgroup[label=Groups] option")
    expect(groups).to_have_text(["Carrier (7)"])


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


def test_typing_replaces_a_cell(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Generator")
    cell = page.get_by_label("p_nom of Berlin lignite")
    cell.click()
    page.keyboard.type("3000")
    expect(cell).to_have_value("3000")
    page.keyboard.press("Escape")
    # Two clicks, or F2, put the cursor behind what is there.
    page.get_by_label("p_nom of Munich gas").click()
    cell.dblclick()
    page.keyboard.type("0")
    expect(cell).to_have_value("25000")
    page.keyboard.press("Escape")
    page.keyboard.press("F2")
    page.keyboard.type("1")
    expect(cell).to_have_value("25001")
    # Ctrl adds a row to the selection, and the cursor stays where it is.
    page.get_by_label("p_nom of Munich gas").click(modifiers=["ControlOrMeta"])
    expect(cell).to_be_focused()
    expect(cell).to_have_value("25001")
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Undo")).to_be_enabled()
    page.keyboard.press("Control+z")
    expect(page.get_by_label("What has just happened")).to_contain_text(
        "Undone in the network: Edit Generator 'Berlin lignite'"
    )
    assert server.session.network.generators.p_nom["Berlin lignite"] == 2500


def test_a_bulk_edit_says_which_scenarios_change(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "set_scenarios", weights={"low": 0.5, "high": 0.5})
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Load")
    page.get_by_label("Attribute").select_option("p_set")
    page.get_by_label("Value", exact=True).fill("5")
    page.get_by_role("button", name="Apply", exact=True).click()
    note = page.locator(".table-bar .note")
    expect(note).to_have_text("Changed 6 in all 2 scenarios.")
    page.get_by_label("Scenarios that change").select_option("only in low")
    page.get_by_label("Value", exact=True).fill("7")
    page.get_by_role("button", name="Apply", exact=True).click()
    expect(note).to_have_text("Changed 6 only in low.")
    demand = server.session.network.loads.p_set
    assert set(demand.xs("low")) == {7} and set(demand.xs("high")) == {5}


def test_the_table_stays_as_one_left_it(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Load")
    page.get_by_label("Add a column").select_option("sign")
    page.get_by_role("columnheader", name="p_set").click()
    # Words in any order, and in different columns.
    page.get_by_label("Filter").fill("load mun")
    rows = page.get_by_role("button", name=re.compile("^Select .* load$"))
    expect(rows).to_have_count(1)
    page.get_by_role("tab", name="Overview").click()
    page.get_by_role("tab", name="Components").click()
    expect(page.get_by_label("Component type")).to_have_value("Load")
    expect(page.get_by_label("Filter")).to_have_value("load mun")
    header = page.get_by_role("columnheader", name="p_set")
    expect(header).to_have_attribute("aria-sort", "ascending")
    expect(page.get_by_role("columnheader", name="sign")).to_be_visible()
    page.get_by_label("Filter").fill("load nowhere")
    expect(page.get_by_text("Nothing fits the filter")).to_be_visible()


def test_the_table_stays_with_a_selection(server: Any, page: Page) -> None:
    components = [{"type": "Bus", "name": "Munich"}]
    in_thread(use_tool, server, "select", components=components)
    page.get_by_role("tab", name="Components").click()
    kind = page.get_by_label("Component type")
    expect(kind).to_have_value("Bus")
    kind.select_option("Load")
    page.get_by_role("tab", name="Overview").click()
    page.get_by_role("tab", name="Components").click()
    expect(kind).to_have_value("Load")
    kind.select_option("Generator")
    gas = page.get_by_role("button", name="Select Munich gas")
    gas.click(modifiers=["Control"])
    expect(gas).to_have_attribute("aria-pressed", "true")
    page.get_by_role("tab", name="Overview").click()
    page.get_by_role("tab", name="Components").click()
    expect(kind).to_have_value("Generator")

    # What the user changes after the agent stays, too.
    in_thread(use_tool, server, "show_table", type="Generator", sort_by="p_nom")
    cost = page.get_by_role("columnheader", name="marginal_cost")
    cost.click()
    page.get_by_label("Add a column").select_option("sign")
    kind.select_option("Load")
    kind.select_option("Generator")
    expect(cost).to_have_attribute("aria-sort", "ascending")
    expect(page.get_by_role("columnheader", name="sign")).to_be_visible()


def test_a_refused_value_stays_to_correct_it(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Generator")
    cell = page.get_by_label("p_nom of Munich gas", exact=True)
    cell.fill("12o")
    cell.press("Tab")
    expect(cell).to_have_attribute("aria-invalid", "true")
    expect(cell).to_have_value("12o")
    expect(cell).to_have_attribute("title", re.compile("still has 2500"))
    # Another edit does not take it away.
    change = {"type": "Load", "attribute": "p_set", "change": "multiply", "value": 2}
    in_thread(use_tool, server, "change_many", **change)
    page.wait_for_timeout(500)
    expect(cell).to_have_value("12o")
    # It also comes back with its row.
    page.get_by_label("Filter").fill("berlin")
    expect(cell).to_have_count(0)
    page.get_by_label("Filter").fill("")
    expect(cell).to_have_value("12o")
    expect(cell).to_have_attribute("aria-invalid", "true")
    cell.fill("120")
    cell.press("Tab")
    expect(cell).to_have_attribute("aria-invalid", "false")
    power = lambda: server.session.network.generators.p_nom["Munich gas"]  # noqa: E731
    eventually(page, power, 120)


def test_keys_work_from_the_fields_of_the_table(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Generator")
    power = lambda: server.session.network.generators.p_nom["Munich gas"]  # noqa: E731
    before = power()
    page.get_by_label("Attribute").select_option("p_nom")
    page.get_by_label("Change", exact=True).select_option("multiply")
    page.get_by_label("Value", exact=True).fill("2")
    page.keyboard.press("Enter")
    eventually(page, power, 2 * before)
    expect(page.get_by_text("Changed 6")).to_be_visible()
    page.keyboard.press("Control+z")
    eventually(page, power, before)

    # Optimize takes what is typed, too.
    cell = page.get_by_label("p_nom of Munich gas", exact=True)
    # The old value can still be on its way to the page.
    expect(cell).to_have_value(f"{before:g}")
    cell.fill("2600")
    page.keyboard.press("Control+Shift+Enter")
    status = lambda: server.session.document.status  # noqa: E731
    eventually(page, lambda: status() in ("running", "solved"), True)
    # A busy computer takes a while.
    in_thread(use_tool, server, "get_state", wait=50)
    assert status() == "solved"
    assert server.session.solved.generators.p_nom["Munich gas"] == 2600


def test_the_table_shows_what_the_agent_proposes(server: Any, page: Page) -> None:
    server.session.preview = True
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Generator")
    table = page.get_by_role("table", name="generators")
    cell = table.get_by_label("p_nom of Berlin lignite")
    before = cell.bounding_box()
    lignite = {"type": "Generator", "name": "Berlin lignite", "values": {"p_nom": 9}}
    gas = {"type": "Generator", "name": "Munich gas"}
    wind = {"type": "Generator", "name": "Wind", "values": {"bus": "Berlin"}}
    in_thread(use_tool, server, "update_components", components=[lignite])
    in_thread(use_tool, server, "delete_components", components=[gas])
    in_thread(use_tool, server, "create_components", components=[wind])

    row = table.get_by_role("row").filter(
        has=page.get_by_label("p_nom of Berlin lignite")
    )
    expect(row).to_have_attribute("data-proposed", "changed")
    expect(cell).to_have_value("2500")
    expect(row).to_contain_text("→ 9")
    # Nothing jumps when the proposal comes.
    after = cell.bounding_box()
    assert before and after and (before["x"], before["y"]) == (after["x"], after["y"])
    removed = table.get_by_role("row").filter(
        has=page.get_by_label("p_nom of Munich gas")
    )
    expect(removed).to_have_attribute("data-proposed", "removed")
    expect(table.get_by_role("row").last).to_contain_text("Wind")

    bar = page.get_by_role("region", name="Proposed changes")
    bar.get_by_role("button", name="Details").click()
    entry = bar.get_by_role("listitem").filter(has_text="Berlin lignite")
    expect(entry).to_contain_text("Capacity 2,500 → 9 MW")
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=f"{folder}/proposal.png")
    bar.get_by_role("button", name="Leave out Munich gas").click()
    expect(removed).not_to_have_attribute("data-proposed", "removed")
    expect(bar).to_contain_text("~1 changed")
    bar.get_by_role("button", name="Apply").click()
    expect(cell).to_have_value("9")
    assert "Munich gas" in server.session.network.generators.index
    assert "Wind" in server.session.network.generators.index
