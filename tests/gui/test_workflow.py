"""Stages that build on each other, set up on the page or by the agent."""

from typing import Any

import pytest
from gui_parts import eventually, in_thread, use_tool
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def open_page(page: Page) -> Any:
    page.get_by_role("tab", name="Optimization").click()
    page.get_by_role("button", name="Workflow").click()
    expect(page.get_by_role("heading", name="Workflow")).to_be_visible()
    return page.get_by_role("region", name="Results of the stages")


def stages(server: Any) -> list[dict[str, Any]]:
    notes = server.session.notes.get("workflow") or {"stages": []}
    return list(notes["stages"])


def test_a_workflow_from_the_page(server: Any, page: Page) -> None:
    results = open_page(page)
    page.get_by_role("button", name="Expansion, dispatch and power flow").click()
    dispatch = page.get_by_role("listitem", name="dispatch")
    dispatch.get_by_role("button", name="Change an input").click()
    change = dispatch.get_by_role("form", name="New change")
    change.get_by_label("Value").fill("1.05")
    change.get_by_role("button", name="Add").click()
    expect(dispatch.get_by_role("list", name="Changes")).to_contain_text(
        "Demand of all loads × 1.05"  # noqa: RUF001
    )
    dispatch.get_by_label("Name of the stage").fill("more demand")
    page.keyboard.press("Enter")
    flow = page.get_by_role("listitem", name="power flow")
    expect(flow.get_by_label("Starts from")).to_have_value("more demand")
    page.get_by_role("button", name="Run 3 stages").click()

    expect(results).to_contain_text("Converged in all 24 snapshots.", timeout=60_000)
    chips = page.get_by_role("group", name="Stage")
    chips.get_by_role("button", name="more demand").click()
    session = server.session
    eventually(page, lambda: session.shown_run(session.document), "more demand")
    results.get_by_role("button", name="Compare the stages in Statistics").click()
    expect(page.get_by_label("Chart", exact=True)).to_have_value("bars")
    expect(page.get_by_text("3 stages")).to_be_visible()
    charts = page.get_by_label("Chart", exact=True).get_by_role("option")
    assert "Over Stage" not in charts.all_text_contents()


def test_stages_are_changed_and_taken_back(server: Any, page: Page) -> None:
    open_page(page)
    page.get_by_role("button", name="Expansion, then dispatch").click()
    page.get_by_role("button", name="Stage", exact=True).click()
    last = page.get_by_role("listitem", name="stage 3")
    last.get_by_label("Starts from").select_option("expansion")
    eventually(page, lambda: stages(server)[2].get("after"), "expansion")
    last.get_by_label("Capacities").select_option("min")
    eventually(page, lambda: stages(server)[2]["handover"]["p_nom"], "min")
    last.get_by_label("Snapshots").select_option("own")
    last.get_by_label("Last snapshot").fill("2030-06-01T05:00")
    page.keyboard.press("Enter")
    window = lambda: stages(server)[2]["options"]["snapshots"]["last"]  # noqa: E731
    eventually(page, window, "2030-06-01T05:00")
    expect(last.get_by_label("Last snapshot")).to_have_value("2030-06-01T05:00")

    # A click into the card counts while it gets its new name, and what is typed stays.
    last.get_by_label("Name of the stage").fill("year")
    last.get_by_role("button", name="Change an input").click()
    last = page.get_by_role("listitem", name="year")
    last.get_by_label("Value").fill("7")
    last.get_by_label("Name of the stage").fill("stage 3")
    page.keyboard.press("Enter")
    last = page.get_by_role("listitem", name="stage 3")
    expect(last.get_by_label("Value")).to_have_value("7")
    last.get_by_role("button", name="Cancel").click()
    last.get_by_label("What it does").select_option("power_flow")
    expect(last.get_by_label("Generators hold the voltage")).to_be_checked()
    eventually(page, lambda: stages(server)[2]["handover"], {"p": "set"})
    page.get_by_role("button", name="Undo", exact=True).last.click()
    expect(last.get_by_label("Capacities")).to_have_value("min")

    # A name that is taken goes back.
    last.get_by_label("Name of the stage").fill("dispatch")
    page.keyboard.press("Enter")
    expect(last.get_by_label("Name of the stage")).to_have_value("stage 3")
    page.get_by_role("button", name="Remove expansion").click()
    expect(page.get_by_role("listitem", name="expansion")).to_have_count(0)
    eventually(page, lambda: "handover" in stages(server)[0], False)

    page.get_by_role("button", name="Edit as YAML").click()
    text = page.get_by_label("The workflow as YAML")
    text.fill("stages: [{name: only, run: fly}]")
    page.get_by_role("button", name="Save", exact=True).last.click()
    expect(page.get_by_role("alert").get_by_text("Stage 'only': run")).to_be_visible()
    text.fill("stages: [{name: only}]")
    page.get_by_role("button", name="Save", exact=True).last.click()
    eventually(page, lambda: stages(server), [{"name": "only"}])
    # What is typed stays when the agent changes the recipe, and the page says so.
    expect(text).to_have_value("stages:\n- name: only\n")
    text.fill("stages: [{name: mine}]")
    in_thread(use_tool, server, "set_workflow", stages=[{"name": "other"}])
    expect(page.get_by_text("The workflow has changed since")).to_be_visible()
    expect(text).to_have_value("stages: [{name: mine}]")
    page.get_by_role("button", name="Discard").click()
    expect(text).to_have_value("stages:\n- name: other\n")
    page.get_by_role("button", name="Show the stages").click()
    expect(page.get_by_role("button", name="Run 1 stage")).to_be_enabled()


def test_a_large_network_in_two_stages(server: Any, page: Page) -> None:
    results = open_page(page)
    page.get_by_role("button", name="Large network").click()
    expansion = page.get_by_role("listitem", name="expansion")
    expansion.get_by_label("Number of segments").fill("8")
    page.keyboard.press("Enter")
    dispatch = page.get_by_role("listitem", name="dispatch")
    dispatch.get_by_label("Snapshots in each window").fill("2")
    page.keyboard.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("less than 'horizon'")
    expect(dispatch.get_by_label("Snapshots in each window")).to_have_value("168")
    dispatch.get_by_label("Overlap of the windows").fill("0")
    page.keyboard.press("Enter")
    dispatch.get_by_label("Snapshots in each window").fill("12")
    page.keyboard.press("Enter")
    windows = {"horizon": 12, "overlap": 0}
    eventually(page, lambda: stages(server)[1]["options"]["rolling_horizon"], windows)
    allow = page.get_by_role("button", name="Allow it for 10,000")
    allow.click()
    expect(allow).to_be_hidden()
    n = server.session.network
    unmet = n.generators.query("carrier == 'load shedding'")
    assert set(unmet.bus) == set(n.loads.bus)
    assert (unmet.p_nom > 0).all()
    page.get_by_role("button", name="Run 2 stages").click()
    expect(results.get_by_role("button", name="dispatch")).to_be_visible(timeout=60_000)
    runs = server.session.document.runs
    sizes = [n.stores.e_nom_opt.sum() for n in runs.values()]
    assert abs(sizes[0] - sizes[1]) < 1
    expansion.get_by_label("Group hours").select_option("settings")
    eventually(page, lambda: "grouped_hours" in stages(server)[0]["options"], False)


def test_a_workflow_of_the_agent(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "show_optimization", part="workflow")
    expect(page.get_by_role("heading", name="Workflow")).to_be_visible()
    keep = {"p_nom": "set", "s_nom": "set", "e_nom": "set"}
    hard = {"name": "hard", "handover": keep, "scale": {"Load": {"p_set": 3}}}
    given = [{"name": "plan"}, hard, {"name": "after", "handover": keep}]
    in_thread(use_tool, server, "set_workflow", stages=given)
    expect(page.get_by_role("listitem", name="hard")).to_be_visible()
    in_thread(use_tool, server, "run_workflow")
    in_thread(use_tool, server, "get_state", wait=50)
    results = page.get_by_role("region", name="Results of the stages")
    expect(results).to_contain_text("No solution: infeasible")
    expect(results).to_contain_text("Not run, because 'hard' has no solution.")
    page.get_by_role("tab", name="Analyze").click()
    expect(page.get_by_role("group", name="Stage")).to_contain_text("no solution")


def test_a_failed_workflow_leads_back_to_its_page(server: Any, page: Page) -> None:
    hard = {"name": "hard", "scale": {"Load": {"p_set": 30}}}
    in_thread(use_tool, server, "set_workflow", stages=[hard])
    in_thread(use_tool, server, "run_workflow")
    in_thread(use_tool, server, "get_state", wait=50)
    page.get_by_role("tab", name="Analyze").click()
    page.get_by_role("button", name="Change the workflow").click()
    expect(page.get_by_role("heading", name="Workflow")).to_be_visible()
