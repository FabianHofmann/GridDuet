"""Changes, the selection and the log that a user and the agent share."""

import re
import time
from typing import Any

import pytest
from gui_parts import (
    BREMEN,
    add,
    eventually,
    explorer,
    in_thread,
    listed,
    new,
    schematic,
    show_list,
    title,
    use_tool,
)
from playwright.sync_api import Page, Route, expect

from gridduet.core import registry
from gridduet.core.settings import read

pytestmark = pytest.mark.e2e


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
    form.get_by_label("Bus", exact=True).select_option("Berlin")
    form.get_by_label("Demand").fill("12.5")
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
    # It is written while the page goes on.
    eventually(page, (server.session.workspace / "mine.nc").is_file, True)


def test_views_remember_what_the_user_did(server: Any, page: Page) -> None:
    results = page.get_by_role("tab", name="Analyze")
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
    page.get_by_role("tab", name="Prepare").click()
    expect(card).to_have_attribute("style", re.compile(re.escape(placed)))

    # Each new component is drawn in the network, not only the first one.
    network = page.get_by_role("tab", name="Prepare")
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
    show_list(page, "Components")
    expect(explorer(page).get_by_role("region", name="Bus")).to_have_count(0)
    expect(results.get_by_role("img", name="new")).to_have_count(0)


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
