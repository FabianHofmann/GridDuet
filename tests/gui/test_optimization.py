"""The settings of the optimization, the solver and custom constraints."""

import re
import time
from functools import partial
from typing import Any

import pytest
from gui_parts import in_thread, use_tool
from playwright.sync_api import Page, expect

from gridduet.core import registry
from gridduet.core.settings import read

pytestmark = pytest.mark.e2e


def test_solver_settings_log_and_cancel(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Optimization settings").click()
    settings = page.get_by_role("region", name="Solver", exact=True)
    settings.get_by_label("Method").select_option("ipm")
    page.get_by_role("tab", name="Solver").click()

    page.get_by_role("button", name="Optimize", exact=True).click()
    page.get_by_role("button", name="Cancel").click()
    status = page.locator(".run")
    expect(status).to_have_text("Optimization cancelled.")

    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(status).to_contain_text("Solved", timeout=60_000)
    expect(page.get_by_label("Solver log")).to_contain_text("IPX")
    page.reload()
    page.get_by_role("button", name="Optimization settings").click()
    expect(settings.get_by_label("Method")).to_have_value("ipm")


def test_the_agent_changes_the_solver_settings(server: Any, page: Page) -> None:
    options = {"solver": "ipm", "time_limit": 60, "mip_rel_gap": 0.07, "presolve": "on"}
    in_thread(use_tool, server, "set_solver_settings", options=options)
    in_thread(use_tool, server, "show_optimization")
    dialog = page.get_by_role("region", name="Solver", exact=True)
    expect(dialog.get_by_label("Method")).to_have_value("ipm")
    expect(dialog.get_by_label("Time limit, seconds")).to_have_value("60")
    expect(dialog.get_by_label("Accepted gap, %")).to_have_value("7")
    expect(dialog.get_by_label("More options")).to_have_value("presolve = on")


def open_time(page: Page) -> Any:
    page.get_by_role("tab", name="Time").click()
    return page.get_by_role("region", name="Time axis")


def test_the_arguments_of_the_optimization(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Optimization").click()
    settings = page.get_by_role("region", name="What to optimize")
    settings.get_by_label("Transmission losses").select_option("secants")
    tolerance = settings.get_by_label("Tolerance, MW")
    tolerance.fill("0.5")
    tolerance.press("Enter")
    expect(settings.get_by_role("button", name="Reset")).to_be_visible()
    settings.get_by_role("button", name="Change the time axis").click()
    settings = page.get_by_role("region", name="Time axis")
    first = settings.get_by_label("First snapshot")
    expect(first).to_have_value("2030-06-01T00:00")
    expect(settings.get_by_role("button", name="Reset")).to_be_hidden()
    # The click on Optimize ends the typing, and the run already has the new value.
    first.fill("2030-06-01T18:00")
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(page.get_by_role("img", name="new")).to_be_visible()
    expect(settings).to_contain_text("Optimizes 6 of 24 snapshots.")
    n = server.session.results
    assert len(n.snapshots) == 6
    assert (n.lines_t.p0 + n.lines_t.p1).sum().sum() > 0
    # Two quick changes do not undo each other.
    last = settings.get_by_label("Last snapshot")
    first.fill("2030-06-01T06:00")
    last.fill("2030-06-01T18:00")
    last.press("Enter")
    expect(settings).to_contain_text("Optimizes 13 of 24 snapshots.")
    # The field shows what the server made of it.
    last.fill("2030-07-15T00:00")
    last.press("Enter")
    expect(last).to_have_value("2030-06-01T23:00")
    first.fill("2030-06-01T18:00")
    first.press("Enter")
    expect(settings).to_contain_text("Optimizes 6 of 24 snapshots.")
    # What does not fit goes back.
    last.fill("2030-06-01T03:00")
    last.press("Enter")
    expect(page.get_by_text("is before the first one")).to_be_visible()
    expect(last).to_have_value("2030-06-01T23:00")
    settings.get_by_role("button", name="Reset").click()
    expect(first).to_have_value("2030-06-01T00:00")
    # The losses are no part of the time axis.
    assert read(server.session.network)["transmission_losses"]["mode"] == "secants"
    page.get_by_role("button", name="Undo").click()
    expect(first).to_have_value("2030-06-01T18:00")
    # What is typed last belongs to the network that is shown then.
    shown = server.session.document.id
    copy = {"name": "Copy"}
    registry.call(server.session, "duplicate_network", copy, "human")
    # Its settings are the same, so they do not tell that the page shows it.
    opened = page.locator('button.network[aria-pressed="true"]')
    expect(opened).to_contain_text("Copy")
    expect(first).to_have_value("2030-06-01T18:00")
    first.fill("2030-06-01T04:00")
    last.fill("2030-06-01T10:00")
    page.get_by_role("button", name="Six German cities").first.click()
    expect(first).to_have_value("2030-06-01T18:00")
    kept = {d.id: read(d.network)["snapshots"] for d in server.session.documents}
    assert kept.pop(shown) == {"first": "2030-06-01T18:00:00"}
    ends = {"first": "2030-06-01T04:00:00", "last": "2030-06-01T10:00:00"}
    assert list(kept.values()) == [ends]


def test_a_quick_undo_is_seen_in_the_field(server: Any, page: Page) -> None:
    def slowly(route: Any) -> None:
        # The server has answered already, but the page does not know it yet.
        answer = route.fetch()
        time.sleep(0.2)
        route.fulfill(response=answer)

    open_time(page)
    first = page.get_by_label("First snapshot")
    expect(first).to_have_value("2030-06-01T00:00")
    for name in ("get_optimization_settings", "set_optimization_settings"):
        page.route(f"**/api/actions/{name}", slowly)
        first.fill("2030-06-01T04:00")
        first.press("Enter")
        page.get_by_role("button", name="Undo").click()
        expect(page.get_by_role("button", name="Redo")).to_be_enabled()
        expect(first).to_have_value("2030-06-01T00:00")
        page.wait_for_timeout(700)
        expect(first).to_have_value("2030-06-01T00:00")


def test_a_field_with_the_cursor_follows_the_agent(server: Any, page: Page) -> None:
    open_time(page)
    first = page.get_by_label("First snapshot")
    first.click()
    change = partial(in_thread, use_tool, server, "set_optimization_settings")
    change(snapshots={"first": "2030-06-01T06:00"})
    expect(first).to_have_value("2030-06-01T06:00")
    # Leaving it does not take that back.
    page.get_by_role("heading", name="Time axis").click()
    page.wait_for_timeout(300)
    expect(first).to_have_value("2030-06-01T06:00")
    kept = {"first": "2030-06-01T06:00:00"}
    assert read(server.session.network)["snapshots"] == kept
    # What is typed stays when the agent changes something.
    first.fill("2030-06-01T08:00")
    change(objective_scaling=0.1)
    page.wait_for_timeout(300)
    expect(first).to_have_value("2030-06-01T08:00")
    first.press("Escape")
    expect(first).to_have_value("2030-06-01T06:00")
    # Another window comes to the front, which saves, but the cursor stays in the field.
    first.fill("2030-06-01T04:00")
    first.dispatch_event("focusout")
    expect(page.get_by_text("Optimizes 20 of 24 snapshots.")).to_be_visible()
    change(snapshots={"first": "2030-06-01T09:00"})
    expect(first).to_have_value("2030-06-01T09:00")
    page.get_by_role("heading", name="Time axis").click()
    page.wait_for_timeout(300)
    kept = {"first": "2030-06-01T09:00:00"}
    assert read(server.session.network)["snapshots"] == kept


def test_the_agent_sets_the_arguments(server: Any, page: Page) -> None:
    server.session.preview = True
    losses = {"mode": "tangents", "segments": 4}
    change = partial(use_tool, server, "set_optimization_settings")
    in_thread(change, transmission_losses=losses, objective_scaling=0.01)
    bar = page.get_by_role("region", name="Proposed changes")
    bar.get_by_role("button", name="Details").click()
    expect(bar).to_contain_text("Transmission losses: tangents, segments 4")
    in_thread(use_tool, server, "show_optimization", part="settings")
    settings = page.get_by_role("region", name="What to optimize")
    expect(settings.get_by_label("Transmission losses")).to_have_value("off")
    bar.get_by_role("button", name="Apply").click()
    expect(settings.get_by_label("Transmission losses")).to_have_value("tangents")
    expect(settings.get_by_role("spinbutton", name="Segments")).to_have_value("4")
    expect(settings.get_by_label("Scale of the objective")).to_have_value("0.01")


def test_hours_are_grouped_and_windows_set(server: Any, page: Page) -> None:
    time_axis = open_time(page)
    charts = page.get_by_role("region", name="Demand, wind and sun")
    expect(charts.get_by_role("img", name="Wind, %")).to_be_visible()
    expect(charts).not_to_contain_text("→")
    time_axis.get_by_label("Group hours").select_option("hours")
    time_axis.get_by_label("Hours in each block").fill("2")
    page.keyboard.press("Enter")
    expect(time_axis).to_contain_text("Takes 24 snapshots together into 12.")
    expect(charts).to_contain_text("→")
    page.get_by_role("button", name="Optimize", exact=True).click()
    solved = page.get_by_text("Solved. Objective").first
    expect(solved).to_be_visible(timeout=60_000)
    assert len(server.session.results.snapshots) == 12

    page.get_by_role("tab", name="Optimization").click()
    settings = page.get_by_role("region", name="What to optimize")
    expect(settings).to_contain_text("all 24 snapshots, taken together into 12.")
    settings.get_by_label("Rolling horizon").fill("6")
    page.keyboard.press("Enter")
    settings.get_by_label("Overlap").fill("2")
    page.keyboard.press("Enter")
    expect(settings).to_contain_text("3 windows have all 12 snapshots")
    expect(settings.get_by_role("alert")).to_contain_text("can expand")
    kept = read(server.session.network)
    assert kept["grouped_hours"] == {"mode": "hours", "hours": 2}
    assert kept["rolling_horizon"] == {"horizon": 6, "overlap": 2}
    # Each page only resets what it shows.
    settings.get_by_role("button", name="Reset").click()
    expect(settings.get_by_label("Rolling horizon")).to_have_value("")
    expect(settings.get_by_label("Overlap")).to_be_hidden()
    assert read(server.session.network)["grouped_hours"]["mode"] == "hours"
    # The agent does the same, and the page follows.
    in_thread(use_tool, server, "open_panel", panel="time")
    change = partial(in_thread, use_tool, server, "set_optimization_settings")
    change(grouped_hours={"mode": "segments"})
    expect(time_axis.get_by_label("Number of segments")).to_have_value("1500")
    change(grouped_hours={"mode": "segments", "segments": 3})
    expect(time_axis.get_by_role("alert")).to_contain_text("8 hours on average")


def test_a_custom_constraint_from_an_example(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Optimization").click()
    panel = page.get_by_role("region", name="Optimization")
    panel.get_by_role("button", name="New constraint").click()
    panel.get_by_role("button", name="Give each generator its own limit").click()
    text = panel.get_by_label("Definition")
    good = text.input_value()
    text.fill(good.replace("sum(generators_p ", "sum(generator_p "))
    panel.get_by_role("button", name="Add", exact=True).click()
    expect(panel.get_by_role("alert")).to_contain_text("Did you mean")
    # What is typed stays while another tab is open.
    page.get_by_role("tab", name="Components").click()
    page.get_by_role("tab", name="Optimization").click()
    text.fill(good)
    panel.get_by_role("button", name="Add", exact=True).click()
    expect(
        panel.get_by_role("heading", name="energy_budget", exact=True)
    ).to_be_visible()
    value = panel.get_by_label("Cologne lignite")
    value.fill("9000")
    value.press("Enter")
    expect(page.get_by_role("button", name="Undo")).to_be_enabled()
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(page.get_by_role("img", name="new")).to_be_visible()
    made = server.session.solved.generators_t.p["Cologne lignite"].sum()
    assert made == pytest.approx(9000, abs=1)
    panel.get_by_role("button", name="Remove").click()
    expect(panel.get_by_text("None yet.")).to_be_visible()
    assert list(server.session.network.optimize.overrides) == []


def test_a_rule_of_pypsa_is_changed_and_switched_off(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Optimization").click()
    panel = page.get_by_role("region", name="Optimization")
    panel.get_by_role("button", name="Formulation").click()
    panel.get_by_label("Search the formulation").fill("generators_ramp_limit_up")
    rule = panel.get_by_role("listitem", name="generators_ramp_limit_up", exact=True)
    rule.get_by_role("button", name="Switch off").click()
    expect(
        panel.get_by_role("heading", name="no_generators_ramp_limit_up")
    ).to_be_visible()
    expect(panel.get_by_text("removes the constraint")).to_be_visible()
    panel.get_by_role("button", name="Formulation").click()
    panel.get_by_label("Kind").select_option("objective")
    panel.get_by_label("Search the formulation").fill("")
    panel.get_by_role("button", name="Change").click()
    text = panel.get_by_label("Definition")
    text.fill(text.input_value().replace("total_cost", "2 * total_cost"))
    panel.get_by_role("button", name="Add", exact=True).click()
    expect(panel.get_by_text("changes the objective")).to_be_visible()
    stored = server.session.network.optimize.overrides
    assert stored["own_objective"]["objective"]["expression"] == "2 * total_cost"


def test_the_agent_proposes_and_shows_a_constraint(server: Any, page: Page) -> None:
    server.session.preview = True
    definition = "constraints: {generators_ramp_limit_up: null}"
    in_thread(use_tool, server, "set_override", name="no_ramps", definition=definition)
    bar = page.get_by_role("region", name="Proposed changes")
    expect(bar).to_contain_text("New custom constraint no_ramps")
    bar.get_by_role("button", name="Details").click()
    expect(bar.locator("pre")).to_contain_text("generators_ramp_limit_up: null")
    in_thread(use_tool, server, "show_optimization", override="no_ramps")
    panel = page.get_by_role("region", name="Optimization")
    expect(panel.get_by_text("The agent proposes this.")).to_be_visible()
    bar.get_by_role("button", name="Apply").click()
    expect(panel.get_by_label("Definition")).to_have_value(re.compile("null"))
    # What the human types is not lost when the agent changes the same.
    panel.get_by_label("Definition").fill("constraints: {}")
    other = "constraints: {generators_ramp_limit_down: null}"
    server.session.preview = False
    change = partial(use_tool, server, "set_override", name="no_ramps")
    in_thread(change, definition=other, replace=True)
    expect(panel.get_by_text("This has changed meanwhile.")).to_be_visible()
    expect(panel.get_by_label("Definition")).to_have_value("constraints: {}")
    panel.get_by_role("button", name="Discard changes").click()
    expect(panel.get_by_label("Definition")).to_have_value(re.compile("down"))
    in_thread(use_tool, server, "show_optimization", search="ramp", kind="constraints")
    expect(panel.get_by_label("Search the formulation")).to_have_value("ramp")


def test_drafts_of_constraints_are_not_lost(server: Any, page: Page) -> None:
    definition = "constraints: {generators_ramp_limit_up: null}"
    registry.call(
        server.session,
        "set_override",
        {"name": "ramps", "definition": definition},
        "human",
    )
    page.get_by_role("tab", name="Optimization").click()
    panel = page.get_by_role("region", name="Optimization")
    text = panel.get_by_label("Definition")
    panel.get_by_role("button", name="New constraint").click()
    panel.get_by_role("button", name="Require a share for a carrier").click()
    text.fill("mine: 1")
    # Another one from the formulation does not replace it.
    panel.get_by_role("button", name="Formulation").click()
    panel.get_by_label("Kind").select_option("objective")
    panel.get_by_role("button", name="Change", exact=True).click()
    expect(text).to_have_value(re.compile("total_cost"))
    panel.get_by_role("button", name="minimum_share").click()
    expect(text).to_have_value("mine: 1")
    # Neither does undo.
    panel.get_by_role("button", name="ramps").click()
    text.fill("changed: 1")
    page.get_by_role("button", name="Undo").click()
    expect(panel.get_by_role("button", name="Add", exact=True)).to_be_visible()
    expect(text).to_have_value("changed: 1")


def test_a_run_asks_about_a_draft(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Optimization").click()
    page.get_by_role("button", name="New constraint").click()
    page.get_by_role("button", name="Limit the energy of a carrier").click()
    page.get_by_role("tab", name="Overview").click()
    # It is still there after the page was loaded again.
    page.reload()
    optimize = page.get_by_role("button", name="Optimize", exact=True)
    optimize.click()
    question = page.get_by_role("dialog", name="Not saved yet")
    expect(question).to_contain_text("energy_limit")
    page.keyboard.press("Escape")
    expect(question).to_be_hidden()
    expect(optimize).to_be_focused()
    assert server.session.run is None
    optimize.click()
    question.get_by_role("button", name="Optimize without it").click()
    status = page.locator(".run")
    expect(status).to_contain_text("Solved", timeout=60_000)
    assert list(server.session.network.optimize.overrides) == []

    # A file would not have it either. This time it is saved.
    page.get_by_role("tab", name="Optimization").click()
    page.get_by_role("button", name="energy_limit").click()
    page.get_by_label("Definition").press("End")
    page.get_by_label("Definition").type(" ")
    optimize.click()
    question.get_by_role("button", name="Save it and optimize").click()
    outcome = page.locator(".outcome")
    expect(outcome).to_contain_text("used, ", timeout=60_000)
    assert list(server.session.network.optimize.overrides) == ["energy_limit"]
    optimize.click()
    expect(question).to_be_hidden()


def test_a_limit_without_effect_is_seen(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Optimization").click()
    limit = {"type": "GlobalConstraint", "name": "CO2", "values": {"sense": "<="}}
    in_thread(use_tool, server, "set_preview", on=False)
    call = partial(registry.call, server.session, actor="human")
    call("create_components", {"components": [limit]})
    limits = page.get_by_role("region", name="Limits")
    expect(limits).to_contain_text("no carrier has a value for co2_emissions")
    lookout = page.get_by_role("region", name="Worth a look before you optimize")
    expect(lookout).to_contain_text("CO2 limits nothing")
    gas = {"type": "Carrier", "name": "gas", "values": {"co2_emissions": 0.2}}
    call("update_components", {"components": [gas]})
    call(
        "update_components",
        {"components": [{**limit, "values": {"constant": 1e6}}]},
    )
    expect(limits).to_contain_text("Covers 2 components: gas 0.2")
    expect(lookout).to_be_hidden()
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(limits).to_contain_text("of 1,000,000 used", timeout=60_000)


def test_a_draft_does_not_replace_what_the_agent_wrote(server: Any, page: Page) -> None:
    call = partial(registry.call, server.session, "set_override", actor="human")
    text = "constraints: {{{}: null}}".format
    call({"name": "ramps", "definition": text("generators_ramp_limit_up")})
    page.get_by_role("tab", name="Optimization").click()
    page.get_by_role("button", name="ramps").click()
    page.get_by_label("Definition").fill("constraints: {links_ramp_limit_up: null}")
    changed = {"name": "ramps", "definition": text("generators_ramp_limit_down")}
    call({**changed, "replace": True})
    page.get_by_role("tab", name="Overview").click()
    page.get_by_role("button", name="Optimize", exact=True).click()
    page.get_by_role("button", name="Save it and optimize").click()
    expect(page.get_by_role("alert")).to_contain_text("has changed meanwhile")
    expect(page.get_by_label("Definition")).to_have_value(re.compile("links_ramp"))
    kept = server.session.network.optimize.overrides["ramps"]["constraints"]
    assert list(kept) == ["generators_ramp_limit_down"]
    assert server.session.run is None
