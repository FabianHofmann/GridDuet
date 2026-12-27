"""Several networks, scenarios and periods."""

import re
from functools import partial
from typing import Any

import pytest
from gui_parts import eventually, in_thread, listed, schematic, title, use_tool
from playwright.sync_api import Page, expect

from gridduet.core import registry

pytestmark = pytest.mark.e2e


def test_what_changes_between_two_scenarios(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "set_scenarios", weights={"calm": 0.5, "wind": 0.5})
    more = {
        "type": "Generator",
        "name": "Hamburg wind",
        "values": {"p_nom": 9000},
    }
    in_thread(use_tool, server, "update_components", components=[more], scenario="wind")
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    page.get_by_role("button", name="What changes?").click()
    panel = page.locator(".between-cases")
    # It explains both cases, which takes a while on a busy computer.
    expect(panel).to_contain_text(
        "p_nom of Hamburg wind rises from 6,000 to 9,000", timeout=60_000
    )
    expect(panel).to_contain_text("The total cost falls")

    # The drawing above has the colours of the change, and any other view its own.
    expect(panel.get_by_label("Colour the network")).to_be_checked()
    legend = page.locator(".legend")
    expect(legend).to_contain_text("calm → wind", timeout=60_000)
    # The network keeps clear of the legend, which is higher than that of the results.
    bars = schematic(page).locator(".busbar")

    def is_clear() -> bool:
        tops = [box["y"] for bar in bars.all() if (box := bar.bounding_box())]
        return min(tops) > legend.evaluate("e => e.getBoundingClientRect().bottom")

    eventually(page, is_clear, True)
    expect(
        schematic(page).locator('.busbar[title^="mean price"]').first
    ).to_be_visible()
    shown = server.session.document.id
    told = {"network": shown, "scenario": "calm", "period": None}
    eventually(page, lambda: server.session.view.get("changes", {}).get("before"), told)
    page.get_by_role("tab", name="Overview").click()
    expect(legend).to_contain_text("Highest loading")
    page.get_by_role("tab", name="Changes").click()
    expect(legend).to_contain_text("calm → wind", timeout=60_000)

    # The agent turns them round, removes the colours and brings them back.
    wind = {"scenario": "wind"}
    in_thread(use_tool, server, "show_changes", before=wind, after=told)
    expect(legend).to_contain_text("wind → calm", timeout=60_000)
    in_thread(use_tool, server, "show_changes", draw=False)
    expect(legend).to_contain_text("Highest loading")
    page.get_by_role("tab", name="Overview").click()
    in_thread(use_tool, server, "show_changes")
    expect(legend).to_contain_text("calm → wind", timeout=60_000)
    legend.get_by_role("button", name="Show the results again").click()
    expect(legend).to_contain_text("Highest loading")

    panel.get_by_role("button", name="Swap").click()
    expect(panel).to_contain_text("p_nom of Hamburg wind falls from 9,000 to 6,000")
    panel.get_by_role("button", name="Hamburg wind").first.click()
    chosen = {"type": "Generator", "name": "Hamburg wind"}
    eventually(page, lambda: server.session.selection, [chosen])
    panel.get_by_role("button", name="Ask the agent").click()
    chat = page.get_by_role("log", name="Conversation")
    question = "What changes from wind to calm, and why?"
    expect(chat.get_by_text(question).first).to_be_visible()

    # A network that is opened meanwhile can be chosen as well.
    page.get_by_role("tab", name="Overview").click()
    in_thread(use_tool, server, "duplicate_network", name="Other")
    page.get_by_role("tab", name="Changes").click()
    options = panel.get_by_label("From", exact=True).locator("option")
    expect(options).to_have_count(4, timeout=60_000)


def test_what_changes_between_two_networks(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    base = server.session.document
    show("duplicate_network", name="More wind")
    wind = {"type": "Generator", "name": "Hamburg wind"}
    solar = {"type": "Generator", "name": "Munich solar"}
    more = {**wind, "values": {"p_nom": 9000}}
    show("update_components", components=[more])
    # As an action, so that the page knows.
    show("delete_components", components=[solar])
    page.get_by_role("button", name="Confirm").click()
    expect(page.get_by_role("dialog", name="Confirmation")).to_have_count(0)
    show("optimize")
    show("get_state", wait=50)

    page.get_by_role("button", name="What changes?").click()
    panel = page.locator(".between-cases")
    # It explains both cases, which takes a while on a busy computer.
    expect(panel).to_contain_text(
        "p_nom of Hamburg wind rises from 6,000 to 9,000", timeout=60_000
    )
    expect(panel).to_contain_text("Munich solar is gone")
    expect(panel.get_by_label("Colour the network")).to_be_checked()
    legend = page.locator(".legend")
    arrow = f"{base.name} → More wind"
    expect(legend).to_contain_text(arrow, timeout=60_000)
    # What the shown network does not have cannot be selected.
    expect(panel.get_by_role("button", name="Hamburg wind").first).to_be_visible()
    expect(panel.get_by_role("button", name="Munich solar")).to_have_count(0)

    # A choice stays while the user looks at the other network.
    panel.get_by_role("button", name="Swap").click()
    expect(legend).to_contain_text(f"More wind → {base.name}", timeout=60_000)
    show("show_cases", networks=[base.id])
    expect(page.get_by_role("banner")).to_contain_text(base.name)
    expect(legend).to_contain_text(f"More wind → {base.name}", timeout=60_000)
    expect(panel.get_by_role("button", name="Munich solar").first).to_be_visible()

    # One without results has no legend, and so no colours of the change either.
    in_thread(
        registry.call, server.session, "new_network", {"template": "example"}, "human"
    )
    third = server.session.document
    expect(legend).to_have_count(0)
    expect(schematic(page).get_by_text("Munich", exact=True)).to_be_visible()
    expect(schematic(page).locator('.busbar[title^="mean price"]')).to_have_count(0)
    show("show_cases", networks=[base.id])
    expect(legend).to_contain_text(f"More wind → {base.name}", timeout=60_000)
    in_thread(server.session.close_network, third)

    # Without a second network there is nothing left to compare.
    other = next(d.id for d in server.session.documents if d is not base)
    in_thread(server.session.close_network, server.session.require_network(other))
    show("select", components=[wind])
    expect(legend).to_contain_text("Highest loading")
    expect(panel).to_have_count(0)


def test_scenarios_and_periods(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Scenarios and periods").click()
    page.get_by_label("First year of each period").fill("2030, 2040")
    page.get_by_role("button", name="Set periods").click()
    page.get_by_role("button", name="Scenarios and periods").click()
    page.get_by_role("button", name="Set scenarios").click()

    scenario = page.get_by_role("group", name="Scenario")
    expect(scenario.get_by_role("button", name="low")).to_have_attribute(
        "aria-pressed", "true"
    )
    page.get_by_role("button", name="only low").click()
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Generator")
    cell = page.get_by_role("table").first.get_by_label("p_nom of Hamburg wind")
    before = cell.input_value()
    cell.fill("77")
    cell.press("Enter")
    scenario.get_by_role("button", name="high").click()
    expect(cell).to_have_value(before)
    scenario.get_by_role("button", name="low").click()
    expect(cell).to_have_value("77")

    page.get_by_role("button", name="Optimize", exact=True).click()
    page.get_by_role("tab", name="Output").click()
    period = page.get_by_role("group", name="Period")
    period.get_by_role("button", name="2040").click()
    expect(period.get_by_role("button", name="2040")).to_have_attribute(
        "aria-pressed", "true"
    )
    slider = page.get_by_role("slider", name="Snapshot")
    expect(slider).to_have_attribute("max", "23", timeout=60_000)


def test_compare_networks(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply")
    area = page.get_by_role("region", name="Statistics")
    networks = page.get_by_role("group", name="Network")
    rows = networks.get_by_role("listitem")
    expect(rows).to_have_count(1)
    first = server.session.document

    # The copy is shown, and gets a name that fits.
    page.get_by_role("button", name="Add a network to compare").click()
    page.get_by_role("button", name="Duplicate this network").click()
    expect(rows).to_have_count(2)
    expect(rows.nth(1)).to_have_attribute("data-shown", "true")
    # The chart stays as it was.
    expect(area.get_by_role("heading", name="Supply")).to_be_visible()
    rows.nth(1).hover()
    rows.nth(1).get_by_role("button", name="Rename").click()
    page.keyboard.type("Coal exit")
    page.keyboard.press("Enter")
    expect(page.get_by_role("banner")).to_contain_text("Coal exit")

    # A click with Ctrl compares it with the other one, which stays in the views.
    base = rows.nth(0).get_by_role("button").first
    base.click(modifiers=["Control"])
    expect(base).to_have_attribute("aria-pressed", "true")
    bars = area.get_by_role("figure").get_by_role("button")
    expect(bars.first).to_have_accessible_name(re.compile(r"Coal exit [\d.]+$"))
    expect(page.get_by_role("banner")).to_contain_text("Coal exit")
    assert server.session.cases.networks == [server.session.document.id, first.id]
    area.get_by_label("Compare", exact=True).select_option("network")
    expect(area.get_by_text("Difference to Coal exit", exact=True)).to_be_visible()

    # The agent does the same, and closing one ends the comparison.
    show("show_cases", networks=[first.id])
    expect(rows.nth(0)).to_have_attribute("data-shown", "true")
    expect(area.get_by_label("Compare", exact=True)).to_have_count(0)
    rows.nth(1).hover()
    rows.nth(1).get_by_role("button", name="Close").click()
    dialog = page.get_by_role("dialog", name="Confirmation")
    expect(dialog).to_contain_text("Close 'Coal exit'")
    dialog.get_by_role("button", name="Confirm").click()
    expect(rows).to_have_count(1)


def test_compare_scenarios_and_periods(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    call = partial(registry.call, server.session, actor="human")
    call("set_scenarios", {"weights": {"calm": 0.5, "windy": 0.5}})
    call("set_investment_periods", {"years": [2030, 2040]})
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply")
    area = page.get_by_role("region", name="Statistics")
    bars = area.get_by_role("figure").get_by_role("button")
    expect(bars.first).to_have_accessible_name(re.compile(r"^\w+ [\d.]+$"))

    # A click with Ctrl adds a scenario, which only the statistics show.
    scenario = page.get_by_role("group", name="Scenario")
    windy = scenario.get_by_role("button", name="windy")
    windy.click(modifiers=["Control"])
    expect(windy).to_have_attribute("aria-pressed", "true")
    expect(bars.first).to_have_accessible_name(re.compile(r"calm [\d.]+$"))
    expect(bars.nth(1)).to_have_accessible_name(re.compile(r"windy [\d.]+$"))
    cases = page.get_by_role("region", name="Cases")
    expect(cases).to_contain_text("Other views show calm, 2030.")
    assert server.session.cases.scenarios == ["calm", "windy"]
    assert server.session.scenario == "calm"

    area.get_by_label("Compare", exact=True).select_option("scenario")
    expect(area.get_by_text("Difference to calm", exact=True)).to_be_visible()
    area.get_by_label("Compare", exact=True).select_option("")
    area.get_by_label("Chart").select_option("time")
    for name in ("calm", "windy"):
        expect(
            area.get_by_role("img", name=f"Supply over time, {name}")
        ).to_be_visible()

    # The agent chooses the same, and what the human sees follows.
    show("show_cases", periods=[2040, 2030], total=True, scenarios=[], expected=True)
    period = page.get_by_role("group", name="Period")
    expect(period.get_by_role("button", name="All", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )
    expect(windy).to_have_attribute("aria-pressed", "false")
    expect(area.get_by_role("img", name="Supply over time, 2040")).to_be_visible()
    area.get_by_label("Chart").select_option("table")
    expect(area.get_by_role("columnheader", name="All periods")).to_be_visible()

    # A plain click goes back to one of them.
    windy.click()
    period.get_by_role("button", name="2030").click()
    expect(area.get_by_role("columnheader", name="Supply")).to_be_visible()
    assert (server.session.scenario, server.session.period) == ("windy", 2030)


def test_typed_values_stay_in_their_scenario(server: Any, page: Page) -> None:
    call = partial(registry.call, server.session, actor="human")
    call("set_scenarios", {"weights": {"calm": 0.5, "windy": 0.5}})
    page.get_by_role("button", name="only calm").click()
    listed(page, "Generator", "Hamburg wind").click()
    expect(title(page)).to_have_text("Hamburg wind")
    page.keyboard.press("Control+e")
    field = page.get_by_label("p_nom of Hamburg wind", exact=True)
    before = field.input_value()
    field.fill("123")
    scenario = page.get_by_role("group", name="Scenario")
    scenario.get_by_role("button", name="windy").click()
    expect(field).to_have_value(before)
    power = lambda: server.session.network.generators.p_nom["calm", "Hamburg wind"]  # noqa: E731
    eventually(page, power, 123)
    assert server.session.network.generators.p_nom["windy", "Hamburg wind"] == 6000

    # Another network starts with edits in all scenarios.
    expect(page.get_by_role("button", name="only windy")).to_have_attribute(
        "aria-pressed", "true"
    )
    call("new_network", {"template": "example"})
    for pending in list(server.session.pending):
        registry.resolve(server.session, pending, True)
    call("set_scenarios", {"weights": {"calm": 0.5, "windy": 0.5}})
    expect(page.get_by_role("button", name="only windy")).to_have_attribute(
        "aria-pressed", "false"
    )


def test_apply_scenarios_of_the_agent(server: Any, page: Page) -> None:
    server.session.preview = True
    weights = {"calm": 0.5, "windy": 0.5}
    in_thread(use_tool, server, "set_scenarios", weights=weights)
    in_thread(use_tool, server, "propose_changes", title="Two winds")
    bar = page.get_by_role("region", name="Proposed changes")
    expect(bar).to_contain_text("calm 0.5, windy 0.5")
    bar.get_by_role("button", name="Apply").click()
    expect(page.get_by_role("group", name="Scenario")).to_be_visible()
