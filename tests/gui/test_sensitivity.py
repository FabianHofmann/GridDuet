"""One value changed over several optimizations."""

from typing import Any

import pytest
from gui_parts import eventually, in_thread, use_tool
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

LIMIT = {"type": "GlobalConstraint", "attribute": "constant", "change": "set"}


@pytest.fixture
def limited(server: Any, page: Page) -> Page:
    """The example, whose lignite may emit less and less."""
    values = {"carrier_attribute": "co2_emissions", "sense": "<=", "constant": 60000}
    limit = {"type": "GlobalConstraint", "name": "CO2 limit", "values": values}
    in_thread(use_tool, server, "create_components", components=[limit])
    lignite = {
        "type": "Carrier",
        "name": "lignite",
        "values": {"co2_emissions": 1.0},
    }
    in_thread(use_tool, server, "update_components", components=[lignite])
    return page


def test_a_sensitivity_from_the_page(server: Any, limited: Page) -> None:
    page = limited
    page.get_by_role("tab", name="Optimization").click()
    page.get_by_role("button", name="Sensitivity").click()
    expect(page.get_by_label("Vary")).to_contain_text("CO2 limit")
    page.get_by_label("To", exact=True).fill("40000")
    page.get_by_label("Runs", exact=True).fill("3")
    values = page.get_by_role("list", name="Values")
    values.get_by_role("button", name="Leave out 50,000").click()
    values.get_by_role("button", name="Value", exact=True).click()
    values.get_by_label("Another value").fill("-1")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Run 3 optimizations").click()

    # Less than nothing has no solution, and the table says so beside the others.
    runs = page.get_by_role("region", name="Runs")
    failed = runs.get_by_role("row").filter(has_text="No solution")
    expect(failed).to_have_count(1, timeout=60_000)
    expect(runs.get_by_role("row", name="60,000 now")).to_contain_text("60,000 now")

    # Each run is a case below its network.
    chips = page.get_by_role("group", name="CO2 limit")
    expect(chips).to_contain_text("no solution")
    chips.get_by_role("button", name="40,000", exact=True).click()
    session = server.session
    eventually(page, lambda: session.shown_run(session.document), "40,000")
    page.get_by_role("tab", name="Analyze").click()
    page.get_by_role("tab", name="Statistics").click()
    chips.get_by_role("button", name="Compare all").click()
    page.get_by_label("Chart", exact=True).select_option("runs")
    drawn = page.get_by_role("group", name="CO2 limit").last
    expect(drawn.get_by_role("button", name="lignite, 60,000").first).to_be_visible()

    # A click on a point shows that run, and it can become a network of its own.
    drawn.get_by_role("button", name="solar, 40,000").first.click()
    eventually(page, lambda: session.shown_run(session.document), "40,000")
    chips.first.get_by_role("button", name="Open CO2 limit 40,000 as a network").click()
    eventually(page, lambda: len(session.documents), 2)
    limit = lambda: session.network.global_constraints.constant["CO2 limit"]  # noqa: E731
    eventually(page, limit, 40000)


def test_a_sensitivity_of_the_agent(server: Any, limited: Page) -> None:
    page = limited
    in_thread(use_tool, server, "show_optimization", part="sensitivity")
    expect(page.get_by_role("heading", name="Sensitivity")).to_be_visible()
    in_thread(use_tool, server, "run_sensitivity", **LIMIT, values=[60000, 40000])
    in_thread(use_tool, server, "get_state", wait=50)
    runs = page.get_by_role("region", name="Runs")
    expect(runs.get_by_role("row")).to_have_count(3)
    change = page.locator('[data-agent="run_sensitivity.change"]')
    # The page takes it over once. What is typed then stays, also on another page.
    expect(page.get_by_label("To", exact=True)).to_have_value("40000")
    change.select_option("multiply")
    page.get_by_label("To", exact=True).fill("3")
    page.get_by_role("button", name="Settings arguments").click()
    page.get_by_role("button", name="Sensitivity").click()
    expect(change).to_have_value("multiply")
    expect(page.get_by_label("To", exact=True)).to_have_value("3")
    in_thread(use_tool, server, "show_cases", runs=["60,000", "40,000"])
    in_thread(use_tool, server, "show_statistics", metric="supply", chart="runs")
    expect(page.get_by_label("Chart", exact=True)).to_have_value("runs")
    expect(page.get_by_role("button", name="lignite, 40,000").first).to_be_visible()


def test_the_page_after_other_networks_and_edits(server: Any, limited: Page) -> None:
    page = limited
    first = server.session.document.id
    in_thread(use_tool, server, "run_sensitivity", **LIMIT, values=[60000, 45000])
    in_thread(use_tool, server, "get_state", wait=50)
    # The page first sees this sensitivity when it comes from another network.
    in_thread(use_tool, server, "new_network", hours=2)
    load = {"type": "Load", "name": "l", "values": {"bus": "b", "p_set": 5}}
    new = [{"type": "Bus", "name": "b"}, load]
    in_thread(use_tool, server, "create_components", components=new)
    in_thread(use_tool, server, "show_optimization", part="sensitivity")
    expect(page.get_by_label("Vary")).to_contain_text("All loads")
    in_thread(use_tool, server, "show_cases", networks=[first])
    in_thread(use_tool, server, "show_optimization", part="sensitivity")
    expect(page.get_by_label("To", exact=True)).to_have_value("45000")
    expect(page.get_by_role("button", name="Run again")).to_be_visible()

    # An old value is not the one that the network has now.
    runs = page.get_by_role("region", name="Runs")
    expect(runs.get_by_role("row", name="60,000 now")).to_be_visible()
    limit = {"type": "GlobalConstraint", "name": "CO2 limit"}
    changed = [{**limit, "values": {"constant": 50000}}]
    in_thread(use_tool, server, "update_components", components=changed)
    expect(runs).to_contain_text("The network has changed since these runs.")
    expect(runs.get_by_role("row", name="60,000 now")).to_have_count(0)


def test_a_failed_sensitivity_leads_back_to_its_page(
    server: Any, limited: Page
) -> None:
    page = limited
    in_thread(use_tool, server, "run_sensitivity", **LIMIT, values=[-1, -2])
    in_thread(use_tool, server, "get_state", wait=50)
    page.get_by_role("tab", name="Analyze").click()
    page.get_by_role("button", name="Change the sensitivity").click()
    expect(page.get_by_role("heading", name="Sensitivity")).to_be_visible()
    expect(page.get_by_label("To", exact=True)).to_have_value("-2")


def test_the_file_keeps_the_runs(server: Any, limited: Page) -> None:
    page, session = limited, server.session
    in_thread(use_tool, server, "run_sensitivity", **LIMIT, values=[60000, 40000])
    chips = page.get_by_role("group", name="CO2 limit")
    expect(chips.get_by_role("button", name="40,000")).to_be_visible(timeout=60_000)

    def save(path: str) -> None:
        page.get_by_role("button", name="Save as").click()
        dialog.get_by_label("File name").fill(path)

    dialog = page.get_by_role("dialog", name="Save as")
    box = dialog.get_by_role("checkbox", name="With the results of the last 2 runs")
    save("without")
    expect(box).to_be_checked()
    box.uncheck()
    dialog.get_by_role("button", name="Save", exact=True).click()
    eventually(page, lambda: session.document.written_path, "without.nc")
    save("with")
    # It is as one has left it.
    expect(box).not_to_be_checked()
    box.check()
    dialog.get_by_role("button", name="Save", exact=True).click()
    eventually(page, lambda: session.document.written_path, "with.nc")

    def load(path: str) -> None:
        page.get_by_role("button", name="Open", exact=True).click()
        page.get_by_role("button", name=path, exact=True).click()

    load("without.nc")
    eventually(page, lambda: session.path, "without.nc")
    expect(chips).to_have_count(0)
    # The file has them, so that nobody has to confirm it.
    in_thread(use_tool, server, "close_network", network=session.documents[0].id)
    load("with.nc")
    chips.get_by_role("button", name="40,000").click()
    eventually(page, lambda: session.shown_run(session.document), "40,000")
