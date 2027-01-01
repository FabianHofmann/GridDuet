"""The statistics of the inputs and the results."""

import re
from functools import partial
from typing import Any

import pandas as pd
import pypsa
import pytest
from gui_parts import (
    MUNICH,
    eventually,
    fold_of,
    in_thread,
    listed,
    scope,
    use_tool,
)
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_the_inputs_have_statistics_without_a_run(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    page.get_by_role("tab", name="Statistics").click()
    area = page.get_by_role("region", name="Statistics of the inputs")
    bars = area.get_by_role("figure", name="Installed capacity")
    expect(bars.get_by_role("button", name="wind")).to_contain_text("6")

    # A click on a bar selects what is behind it, and the chart follows each edit.
    bars.get_by_role("button", name="lignite").locator(".bars-name").click()
    eventually(page, lambda: len(server.session.selection), 2)
    wind = {"type": "Generator", "name": "Hamburg wind", "values": {"p_nom": 9000}}
    show("update_components", components=[wind])
    expect(bars.get_by_role("button", name="wind")).to_contain_text("9")

    area.get_by_role("button", name="Demand", exact=True).click()
    expect(area.get_by_label("Group by")).to_have_value("bus")
    area.get_by_label("Chart", exact=True).select_option("Over time")
    demand = area.get_by_role("img", name="Demand over time")
    expect(demand.locator(".area")).to_have_count(6)
    # There is no moment of the results to go to.
    demand.click()
    page.wait_for_timeout(300)
    assert "error" not in page.locator("body").inner_text().lower()
    area.get_by_role("button", name="Availability", exact=True).click()
    lines = area.get_by_role("img", name="Availability over time")
    expect(lines.locator(".line")).to_have_count(2)

    # Each request goes to its own tab, and each tab keeps its choices.
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply")
    results = page.get_by_role("region", name="Statistics", exact=True)
    expect(results.get_by_role("heading", name="Supply")).to_be_visible()
    show("show_statistics", metric="marginal_cost", group_by="name")
    expect(area.get_by_role("heading", name="Marginal cost")).to_be_visible()
    page.wait_for_timeout(500)
    view = server.session.view
    assert view["panel"] == "input_statistics"
    # Both follow the same selection.
    listed(page, "Bus", "Munich").click()
    expect(scope(page)).to_contain_text("Munich")
    assert view["statistics"]["metric"] == "marginal_cost"
    page.get_by_role("tab", name="Analyze").click()
    expect(results.get_by_role("heading", name="Supply")).to_be_visible()


def test_each_statistics_tab_takes_its_requests(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    # Both reach the page at once, so the tab of the first one does not open.
    with server.session.lock:
        for metric in ("demand", "supply"):
            server.session.show("show_statistics", metric=metric)
    server.session.publish()
    results = page.get_by_role("region", name="Statistics", exact=True)
    expect(results.get_by_role("heading", name="Supply")).to_be_visible()
    show("show_statistics", metric="price")
    expect(results.get_by_role("heading", name="Price")).to_be_visible()
    page.get_by_role("tab", name="Prepare").click()
    page.get_by_role("tab", name="Statistics").click()
    area = page.get_by_role("region", name="Statistics of the inputs")
    expect(area.get_by_role("heading", name="Demand")).to_be_visible()


def test_the_inputs_of_one_day_and_one_period(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("new_network", hours=72)
    load = {"type": "Load", "name": "town", "values": {"bus": "b", "p_set": 5}}
    show("create_components", components=[{"type": "Bus", "name": "b"}, load])
    show("show_statistics", metric="demand", chart="time", snapshot=30, span="Day")
    area = page.get_by_role("region", name="Statistics of the inputs")
    slider = area.get_by_role("slider", name="Day")
    expect(slider).to_have_attribute("aria-valuetext", "Day 2 of 3")
    slider.press("ArrowRight")
    expect(area).to_contain_text("Day 3 of 3")
    page.wait_for_timeout(500)
    assert server.session.view["statistics"]["snapshot"] == 48

    show("set_investment_periods", years=[2030, 2040])
    choice = page.get_by_role("group", name="Period")
    choice.get_by_role("button", name="2040").click()
    expect(choice.get_by_role("button", name="2040")).to_have_attribute(
        "aria-pressed", "true"
    )
    expect(area.get_by_role("img", name="Demand over time")).to_be_visible()


def test_the_statistics_follow_the_selection(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="net_balance")
    area = page.get_by_role("region", name="Statistics")
    line, note = scope(page), area.get_by_role("note", name="Selection")
    bars = area.get_by_role("figure").get_by_role("button")
    everything = line.get_by_role("button", name="Show the whole network")
    only = line.get_by_role("button", name="Only the selection")
    expect(line).to_contain_text("Whole network")
    expect(everything).to_have_count(0)
    expect(bars.filter(has_text="lignite")).to_have_count(1)

    # A click on the left is enough, also for a group.
    listed(page, "Bus", "Munich").click()
    expect(line).to_contain_text("Munich")
    expect(bars.filter(has_text="solar")).to_have_count(1)
    expect(bars.filter(has_text="lignite")).to_have_count(0)
    show("select", groups=[{"group": "carrier", "label": "lignite"}])
    expect(line).to_contain_text("lignite")
    expect(bars).to_have_count(1)

    # One click resets it, together with the selection.
    everything.click()
    expect(line).to_contain_text("Whole network")
    expect(bars.filter(has_text="solar")).to_have_count(1)
    assert server.session.selection == []

    # A click on the chart keeps it, until something else is selected.
    count = bars.count()
    bars.filter(has_text="lignite").locator(".bars-name").click()
    expect(only).to_have_attribute("title", re.compile("Show only lignite"))
    expect(bars).to_have_count(count)
    page.wait_for_timeout(500)
    assert len(server.session.selection) == 2
    assert server.session.view["statistics"]["components"] is None
    only.click()
    expect(line).to_contain_text("Berlin lignite and Cologne lignite")
    expect(bars).to_have_count(1)
    # The same selection counts if it is made on the left.
    everything.click()
    bars.filter(has_text="lignite").locator(".bars-name").click()
    expect(only).to_be_visible()
    show("select", groups=[{"group": "carrier", "label": "lignite"}])
    expect(line).to_contain_text("lignite")
    expect(bars).to_have_count(1)
    listed(page, "Bus", "Munich").click()
    expect(bars.filter(has_text="solar")).to_have_count(1)
    solar = bars.filter(has_text="solar").locator(".bars-name")
    # What the chart shows is no part of what is picked in it, also taken back.
    solar.click(modifiers=["ControlOrMeta"])
    expect(only).to_have_attribute("title", re.compile("Show only solar"))
    solar.click(modifiers=["ControlOrMeta"])
    expect(only).to_have_count(0)
    expect(line).to_contain_text("Munich")
    solar.click()
    expect(line).to_contain_text("Munich")
    expect(only).to_have_attribute("title", re.compile("Show only solar"))
    # Selected again on the left, after something else, it counts.
    listed(page, "Bus", "Hamburg").click()
    expect(line).to_contain_text("Hamburg")
    listed(page, "Generator", "Munich solar").click()
    expect(line).to_contain_text("Munich solar")
    expect(only).to_have_count(0)

    # What has nothing in the chart says so beside the way back.
    area.get_by_role("button", name="Curtailment").click()
    listed(page, "Line", "Berlin-Munich").click()
    expect(note).to_contain_text("No curtailment for Berlin-Munich")
    expect(everything).to_be_visible()
    # Its two ends cancel out in total, but not on the map.
    show("show_statistics", metric="curtailment", chart="map")
    expect(note).to_contain_text("No curtailment for Berlin-Munich")
    expect(area.get_by_text("no coordinates")).to_have_count(0)
    show("show_statistics", metric="energy_balance", chart="map")
    expect(line).to_contain_text("Berlin-Munich")

    # The agent can do the same.
    show("show_statistics", metric="supply", components=[MUNICH])
    expect(line).to_contain_text("Munich")
    assert server.session.selection == [MUNICH]
    show("show_statistics", metric="supply", chart="time")
    expect(line).to_contain_text("Munich")
    page.wait_for_timeout(500)
    assert server.session.view["statistics"]["components"] == [MUNICH]
    show("show_statistics", metric="supply", components=[])
    expect(line).to_contain_text("Whole network")


def test_an_energy_carrier_is_selected_on_the_left(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply")
    area = page.get_by_role("region", name="Statistics")
    line, note = scope(page), area.get_by_role("note", name="Selection")
    expect(area.get_by_label("Energy carrier")).to_have_count(0)
    mixed = area.get_by_text("Adds up AC and hydrogen")
    expect(mixed).to_be_visible()
    bars = area.get_by_role("figure").get_by_role("button")
    expect(bars.filter(has_text="wind")).to_have_count(1)
    tree = fold_of(page, "Energy carrier")
    tree.get_by_role("button", name="hydrogen", exact=True).click()
    expect(line).to_contain_text("hydrogen")
    expect(bars).to_have_count(1)
    expect(mixed).to_have_count(0)
    # What is stored and used again cancels out, unless each component is apart.
    show("show_statistics", metric="net_balance")
    expect(note).to_contain_text("the net balance is zero for hydrogen")
    area.get_by_label("Group by").select_option("name")
    expect(bars).to_have_count(2)
    show("show_statistics", metric="supply")
    # Side by side, they are not added up.
    line.get_by_role("button", name="Show the whole network").click()
    area.get_by_label("Group by").select_option("bus_carrier")
    expect(bars).to_have_count(2)
    expect(mixed).to_have_count(0)


def test_the_statistics_answer_with_charts(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Optimize", exact=True).click()
    page.get_by_role("tab", name="Analyze").click()
    page.get_by_role("tab", name="Statistics").click()
    area = page.get_by_role("region", name="Statistics")
    kind = area.get_by_label("Chart", exact=True)
    # The energy balance has a bar for each energy carrier, with all technologies.
    balance = area.get_by_role("figure", name="Energy balance")
    expect(balance.get_by_role("button")).to_have_count(2, timeout=60_000)
    key = area.get_by_role("table")
    expect(key).to_contain_text("Withdrawal")
    expect(key.get_by_role("row", name="wind")).to_be_visible()
    group, split = area.get_by_label("Group by"), area.get_by_label("Split by")
    expect(group).to_have_value("bus_carrier")
    expect(split).to_have_value("carrier")

    # What the balance splits by itself is no choice for other statistics.
    group.select_option("bus")
    expect(split).to_have_value("carrier")
    area.get_by_role("button", name="Capacity", exact=True).click()
    expect(split).to_have_value("")
    area.get_by_role("button", name="Energy balance").click()
    group.select_option("bus_carrier")
    split.select_option("carrier")

    split.select_option("")
    expect(key).to_have_count(0)
    expect(split).to_have_value("")
    split.select_option("carrier")
    expect(key).to_be_visible()

    # What is stored and used again cancels out in the net balance only.
    group.select_option("carrier")
    both = balance.locator(".bars-row").filter(has_text="battery").locator(".piece")
    expect(both).to_have_count(2)
    kind.select_option("Table")
    expect(area.get_by_role("columnheader")).to_have_text(
        [re.compile("Wh"), "Supply", "Withdrawal", "Net"]
    )
    kind.select_option("Bars")
    area.get_by_role("button", name="Net balance").click()
    bars = area.get_by_role("figure", name="Net balance")
    expect(bars.get_by_role("button")).to_have_count(6)

    # A click on a bar selects what is behind it, and the chart can stay with that.
    bars.get_by_role("button", name="lignite").locator(".bars-name").click()
    eventually(page, lambda: len(server.session.selection), 2)
    page.get_by_role("button", name="Only the selection").click()
    expect(bars.get_by_role("button")).to_have_count(1)
    page.get_by_role("button", name="Show the whole network").click()
    expect(bars.get_by_role("button")).to_have_count(6)

    area.get_by_role("button", name="Energy balance").click()
    kind.select_option("Over time")
    chart = area.get_by_role("img", name="Energy balance over time")
    expect(chart.locator(".area").first).to_be_visible()
    kind.select_option("Duration")
    expect(area.get_by_role("img", name="Energy balance, sorted")).to_be_visible()
    kind.select_option("Day pattern")
    expect(area).to_contain_text("at least two days")

    # Costs have no values over time, so they are shown as bars.
    area.get_by_role("button", name="Total cost").click()
    expect(area.get_by_role("figure", name="Total cost")).to_be_visible()
    expect(kind.get_by_role("option", name="Over time")).to_be_disabled()
    area.get_by_role("button", name="Filter").click()
    area.get_by_role("checkbox", name="lignite").check()
    expect(area.get_by_role("figure").get_by_role("button")).to_have_count(1)
    area.get_by_role("button", name="Show everything").click()
    page.keyboard.press("Escape")

    area.get_by_role("button", name="Capacity", exact=True).click()
    kind.select_option("Table")
    area.get_by_label("Split by").select_option("bus")
    with page.expect_download() as download:
        area.get_by_role("button", name="Save as CSV").click()
    text = download.value.path().read_text()
    assert text.splitlines()[0].endswith('"Capacity, MW"')
    assert len(text.splitlines()) == 6
    kind.select_option("Map")
    # Five cities have power plants. The bus for hydrogen is at one of them.
    spots = area.get_by_role("group", name="Capacity on the map").get_by_role("button")
    expect(spots).to_have_count(5)
    area.get_by_role("button", name="Price", exact=True).click()
    # The scale has the colours of the circles.
    ramp = area.locator(".ramp").evaluate("e => getComputedStyle(e).backgroundImage")
    lowest, *_, highest = re.findall(r"rgb\([^)]+\)", ramp)
    circles = area.locator(".pie-map .spot circle:not(.target)")
    fills = circles.evaluate_all("all => all.map(e => getComputedStyle(e).fill)")
    assert {lowest, highest} <= set(fills)


def test_a_clicked_bar_stays_marked(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("show_statistics", metric="installed_capacity")
    area = page.get_by_role("region", name="Statistics of the inputs")
    chart = area.get_by_role("figure")
    line = scope(page)
    lignite = chart.get_by_role("button", name="lignite")
    gas = chart.get_by_role("button", name="gas")
    lignite.locator(".bars-name").click()
    expect(lignite).to_have_attribute("aria-pressed", "true")
    expect(gas).to_have_attribute("aria-pressed", "false")
    expect(line).to_contain_text("Selected: lignite")
    gas.locator(".bars-name").click(modifiers=["Control"])
    expect(gas).to_have_attribute("aria-pressed", "true")
    expect(line).to_contain_text("Selected: lignite and gas")
    lignite.locator(".bars-name").click(modifiers=["Control"])
    expect(lignite).to_have_attribute("aria-pressed", "false")
    expect(line).to_contain_text("Selected: gas")

    # What another mark takes away is not marked any more.
    area.get_by_label("Group by").select_option("bus")
    munich = chart.get_by_role("button", name="Munich")
    munich.locator(".bars-name").click()
    expect(munich).to_have_attribute("aria-pressed", "true")
    area.get_by_label("Group by").select_option("carrier")
    expect(gas).to_have_attribute("aria-pressed", "false")
    gas.locator(".bars-name").click(modifiers=["Control"])
    gas.locator(".bars-name").click(modifiers=["Control"])
    expect(gas).to_have_attribute("aria-pressed", "false")
    area.get_by_label("Group by").select_option("bus")
    expect(munich).to_have_attribute("aria-pressed", "false")
    area.get_by_label("Group by").select_option("carrier")
    gas.locator(".bars-name").click()
    expect(gas).to_have_attribute("aria-pressed", "true")

    # It is also marked in another chart, but not once something else is selected.
    area.get_by_label("Chart", exact=True).select_option("Table")
    row = area.get_by_role("table").get_by_role("button", name="gas")
    expect(row).to_have_attribute("aria-pressed", "true")
    munich = {"components": [MUNICH]}
    show("select", **munich)
    expect(line).to_contain_text("Munich")
    show("select", components=[])
    expect(row).to_have_attribute("aria-pressed", "false")


def test_a_place_has_one_pie(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    network = server.session.network
    x, y = network.buses.loc["Hamburg", ["x", "y"]]
    place = {"carrier": "hydrogen", "x": x, "y": y}
    names = ["Hamburg gas grid", "Hamburg H2"]
    buses = [{"type": "Bus", "name": name, "values": place} for name in names]
    unit = {"bus": names[0], "carrier": "gas", "p_nom": 500}
    plant = {"type": "Generator", "name": "Reformer", "values": unit}
    farm = {"bus": names[0], "carrier": "wind", "p_nom": 1000}
    wind = {"type": "Generator", "name": "Offshore", "values": farm}
    show("create_components", components=[*buses, plant, wind])
    show("show_statistics", metric="installed_capacity", chart="map")
    area = page.get_by_role("region", name="Statistics of the inputs")
    spots = area.locator(".pie-map .spot")
    pie = area.get_by_role("button", name="Hamburg and 1 more at this place")
    expect(pie).to_have_count(1)
    expect(spots).to_have_count(5)
    expect(pie.locator("path")).to_have_count(2)
    # It adds up the wind farm at one bus and the new plant at the other.
    pie.hover()
    tip = page.get_by_role("tooltip")
    expect(tip).to_contain_text(re.compile(r"7[.,]0\d* .W ?wind"))
    pie.click()
    names = lambda: {ref["name"] for ref in server.session.selection}  # noqa: E731
    at_hamburg = {
        "Offshore",
        "Hamburg wind",
        "Hamburg storage electrolyser",
        "Reformer",
    }
    eventually(page, names, at_hamburg)
    expect(pie).to_have_attribute("aria-pressed", "true")


def test_the_map_of_prices_shows_one_energy_carrier(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="price", chart="map")
    area = page.get_by_role("region", name="Statistics", exact=True)
    spots = area.locator(".pie-map .spot")
    choice = area.get_by_label("Energy carrier")
    expect(choice).to_have_value("AC")
    expect(spots).to_have_count(6)
    choice.select_option("hydrogen")
    expect(spots).to_have_count(1)

    # Other charts show all of them again, and so does a selection without hydrogen.
    kind = area.get_by_label("Chart", exact=True)
    kind.select_option("Bars")
    expect(area.get_by_role("figure").get_by_role("button")).to_have_count(2)
    expect(area.get_by_role("button", name="Filter", exact=True)).to_be_visible()
    kind.select_option("Map")
    expect(spots).to_have_count(1)
    show("select", components=[MUNICH])
    expect(spots).to_have_count(1)
    expect(choice).to_have_count(0)
    show("select", components=[])

    # Energy carriers without a value do not count, also if they have many buses.
    stops = [
        {
            "type": "Bus",
            "name": f"Stop {i}",
            "values": {"carrier": "EV", "x": 10, "y": 48 + i / 10},
        }
        for i in range(9)
    ]
    show("create_components", components=stops)
    show("show_statistics", metric="availability", chart="map")
    inputs = page.get_by_role("region", name="Statistics of the inputs")
    expect(inputs.locator(".pie-map .spot")).to_have_count(2)
    show("undo")
    show("show_statistics", metric="price", chart="map", where={"bus_carrier": ["AC"]})
    expect(choice).to_have_value("AC")
    where = lambda: server.session.view["statistics"]["where"]  # noqa: E731
    eventually(page, where, {"bus_carrier": ["AC"]})


def test_a_map_of_means_offers_every_energy_carrier(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    many = [f"c{i:02}" for i in range(30)]
    carriers = [{"type": "Carrier", "name": name} for name in many]
    carriers[1]["values"] = {"nice_name": "Second"}
    buses = [
        {
            "type": "Bus",
            "name": f"Bus {name}",
            "values": {"carrier": name, "x": 10, "y": 48 + i / 10},
        }
        for i, name in enumerate(many)
    ]
    # The last has no generator, so it has no cost.
    generators = [
        {
            "type": "Generator",
            "name": f"Plant {name}",
            "values": {"bus": f"Bus {name}", "p_nom": 1, "marginal_cost": i + 1},
        }
        for i, name in enumerate(many[:-1])
    ]
    show("create_components", components=[*carriers, *buses, *generators])
    asked = {"metric": "marginal_cost", "chart": "map"}
    show("show_statistics", **asked, where={"bus_carrier": ["c01"]})
    area = page.get_by_role("region", name="Statistics of the inputs")
    choice = area.get_by_label("Energy carrier")
    expect(choice.locator("option")).to_have_count(30)
    expect(choice).to_have_value("c01")
    expect(choice.locator("option:checked")).to_have_text("Second")
    expect(area.locator(".pie-map .spot")).to_have_count(1)
    show("show_statistics", **asked, where={"bus_carrier": ["c29"]})
    expect(choice).to_have_value("c29")
    expect(area.locator(".pie-map .spot")).to_have_count(0)


def test_the_energy_carrier_stays_while_the_map_loads(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    values = {"bus": "Hamburg storage h2", "marginal_cost": 5, "capital_cost": 7}
    plant = {"type": "Generator", "name": "Plant", "values": values}
    show("create_components", components=[plant])
    held = []

    def hold(route: Any) -> None:
        if (route.request.post_data_json or {}).get("group_by") == "bus_carrier":
            held.append(route)
        else:
            route.continue_()

    page.route("**/get_analysis", hold)
    where = {"bus_carrier": ["hydrogen"]}
    show("show_statistics", metric="investment_cost", chart="map", where=where)
    area = page.get_by_role("region", name="Statistics of the inputs")
    eventually(page, lambda: len(held) > 0, True)
    expect(area.locator(".pie-map .spot")).to_have_count(1)
    expect(area.get_by_label("Energy carrier")).to_have_value("hydrogen")
    eventually(page, lambda: server.session.view["statistics"]["where"], where)
    for route in held:
        route.continue_()
    page.unroute("**/get_analysis")
    expect(area.get_by_label("Energy carrier")).to_have_value("hydrogen")


def test_a_price_map_of_a_part_goes_into_the_report(server: Any, page: Page) -> None:
    """The part has one energy carrier, and the network has several."""
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("select", components=[MUNICH])
    show("show_statistics", metric="price", chart="map")
    area = page.get_by_role("region", name="Statistics", exact=True)
    expect(area.locator(".pie-map .spot")).to_have_count(1)
    area.get_by_role("button", name="Add to report").click()
    expect(page.get_by_role("group", name="Added to the report")).to_be_visible()
    [block] = server.session.notes["report"]["blocks"]
    assert block["where"] == {"bus_carrier": ["AC"]}


def test_a_time_of_several_years_shows_them(server: Any, page: Page) -> None:
    n = server.session.network
    varying = {
        (c.name, attr): table.to_numpy()
        for c in n.components
        for attr, table in c.dynamic.items()
        if len(table.columns)
    }
    n.set_snapshots(pd.date_range("1950-01-01", periods=len(n.snapshots), freq="YS"))
    for (type_, attr), values in varying.items():
        n.components[type_].dynamic[attr][:] = values
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="supply", chart="time")
    results = page.get_by_role("region", name="Statistics", exact=True)
    chart = results.get_by_role("img", name="Supply over time")
    expect(chart).to_contain_text("1950-01-01")
    expect(chart).to_contain_text("1973-01-01")
    show("show_overview", snapshot=1)
    expect(page.locator(".time-bar .time")).to_have_text("1951-01-01 00:00")


def test_a_click_on_the_price_of_a_limit_keeps_the_others(
    server: Any, page: Page
) -> None:
    show = partial(in_thread, use_tool, server)
    limits = [
        {"type": "GlobalConstraint", "name": name, "values": {"constant": amount}}
        for name, amount in (("strict", 1000), ("loose", 1e9))
    ]
    show("create_components", components=limits)
    show("optimize")
    show("get_state", wait=50)
    show("show_statistics", metric="limit_price")
    results = page.get_by_role("region", name="Statistics", exact=True)
    bars = results.get_by_role("figure", name="Price of limits")
    bars.get_by_role("button", name="strict").locator(".bars-name").click()
    eventually(
        page, lambda: [ref["name"] for ref in server.session.selection], ["strict"]
    )
    page.wait_for_timeout(500)
    expect(bars.get_by_role("button", name="loose")).to_be_visible()


def test_a_map_has_two_statistics_and_kinds_of_lines(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    pipe = {"bus0": "Hamburg H2", "bus1": "Berlin H2"}
    n = server.session.network
    buses = [
        {
            "type": "Bus",
            "name": f"{city} H2",
            "values": {
                "carrier": "H2",
                "x": n.buses.at[city, "x"],
                "y": n.buses.at[city, "y"],
            },
        }
        for city in ("Hamburg", "Berlin")
    ]
    size = {"p_nom_extendable": True, "capital_cost": 10.0}
    parts = [
        ("Link", "new", {**pipe, "carrier": "new pipeline", **size}),
        ("Link", "old", {**pipe, "carrier": "converted pipeline", "p_nom": 40.0}),
        (
            "Link",
            "cell",
            {"bus0": "Hamburg", "bus1": "Hamburg H2", "carrier": "cell", **size},
        ),
        ("Load", "plant", {"bus": "Berlin H2", "p_set": 100.0}),
        ("Store", "cavern", {"bus": "Hamburg H2", "carrier": "cavern", "e_nom": 500.0}),
    ]
    others = [{"type": t, "name": name, "values": v} for t, name, v in parts]
    show("create_components", components=[*buses, *others])
    show("optimize")
    show("get_state", wait=50)
    hydrogen = {"bus_carrier": ["H2"]}
    show("show_statistics", metric="capacity", chart="map", where=hydrogen)
    area = page.get_by_role("region", name="Statistics", exact=True)
    expect(area.locator(".pie-map .spot").first).to_be_visible()

    area.get_by_label("Second statistic").select_option("storage_capacity")
    expect(area.get_by_role("heading", level=2)).to_have_text(
        "Capacity and storage capacity"
    )
    cavern = area.get_by_role("button", name="Hamburg H2, storage capacity")
    expect(cavern).to_be_visible()
    cavern.hover()
    expect(page.get_by_role("tooltip")).to_contain_text(re.compile(r"500 MWh ?cavern"))
    area.get_by_label("Lines", exact=True).select_option("capacity")
    flows = area.locator(".flow line")
    expect(flows).to_have_count(1)
    area.get_by_label("Lines by").select_option("carrier")
    expect(flows).to_have_count(2)
    # Beside each other, and not on top.
    ends = [line.get_attribute("x1") for line in flows.all()]
    assert len(set(ends)) == 2
    key = area.get_by_role("list", name="Lines", exact=True)
    expect(key).to_contain_text("converted pipeline")
    area.get_by_label("Lines by").select_option("new_or_existing")
    expect(key.get_by_role("listitem")).to_have_count(2)
    expect(key).to_contain_text("Existing")
    area.get_by_label("Split by").select_option("new_or_existing")
    expect(area.get_by_role("table").first).to_contain_text("New")

    # The agent knows what is shown, and a click selects what is in that half.
    view = lambda: server.session.view.get("statistics")  # noqa: E731
    wanted = {
        "second": "storage_capacity",
        "lines_by": "new_or_existing",
        "split_by": "new_or_existing",
    }
    eventually(page, lambda: wanted.items() <= (view() or {}).items(), True)
    cavern.click()
    names = lambda: {ref["name"] for ref in server.session.selection}  # noqa: E731
    eventually(page, names, {"cavern"})

    area.get_by_role("button", name="Add to report").click()
    added = lambda: [  # noqa: E731
        (block["second"], block["lines_by"], block["split_by"])
        for block in (server.session.notes.get("report") or {"blocks": []})["blocks"]
        if block["kind"] == "chart"
    ]
    eventually(page, added, [tuple(wanted.values())])
    show("open_panel", panel="report")
    figure = page.get_by_role("region", name="Report", exact=True).locator(".pie-map")
    expect(figure.locator(".spot")).not_to_have_count(0)
    expect(figure.locator(".flow")).to_have_count(2)


def test_years_have_a_line_for_each_pathway(server: Any, page: Page) -> None:
    demand = {"early_2030": 100, "early_2040": 200, "late_2030": 300, "late_2050": 90}
    for name, amount in demand.items():
        n = pypsa.Network(snapshots=[0, 1])
        n.name = name
        n.add("Carrier", ["wind", "gas"], color=["#3b7dd8", "#c75a2b"])
        n.add("Bus", "A", carrier="AC")
        n.add("Load", "town", bus="A", p_set=amount)
        n.add(
            "Generator",
            f"wind {name}",
            bus="A",
            carrier="wind",
            p_nom=80,
            marginal_cost=1,
        )
        n.add("Generator", "gas", bus="A", carrier="gas", p_nom=900, marginal_cost=50)
        n.optimize(log_to_console=False)
        in_thread(server.session.add_network, n, None)
    show = partial(in_thread, use_tool, server)
    show("show_statistics", metric="supply", chart="years")
    area = page.get_by_role("region", name="Statistics", exact=True)
    chart = area.get_by_role("group", name="Supply over the years")
    early = chart.get_by_role("button", name=re.compile("^early, "))
    expect(early).to_have_count(2)
    expect(early.first).to_have_accessible_name("early, 2030: 200 MWh")
    early.first.hover()
    tip = page.get_by_role("tooltip")
    expect(tip).to_contain_text(re.compile(r"2030.*200 MWh.*early.*600 MWh.*late"))

    # A selected technology has other components in the other years.
    wind = {"group": "carrier", "label": "wind"}
    in_thread(use_tool, server, "select", groups=[wind])
    expect(early.first).to_have_accessible_name("early, 2030: 160 MWh")
    expect(early).to_have_count(2)
    in_thread(use_tool, server, "select", components=[])
    expect(early.first).to_have_accessible_name("early, 2030: 200 MWh")

    # Each technology has a line in the chart of its pathway.
    area.get_by_label("Group by").select_option("carrier")
    late = area.get_by_role("group", name="Supply over the years, late")
    expect(late.get_by_role("button", name="gas, 2030: 440 MWh")).to_be_visible()

    # A year that a name does not tell can be written down.
    area.get_by_text("Year of each network").click()
    year = area.get_by_label("Year of late_2050")
    year.fill("2040")
    year.press("Enter")
    expect(late.get_by_role("button", name="gas, 2040: 20.0 MWh")).to_be_visible()
    assert [d.notes.get("pathway") for d in server.session.documents][-1] == {
        "year": 2040,
        "name": "late",
    }

    # A point shows its network in all views.
    late.get_by_role("button", name="gas, 2030: 440 MWh").click()
    eventually(page, lambda: server.session.document.name, "late_2030")
    expect(late.get_by_role("button", name="gas, 2040: 20.0 MWh")).to_be_visible()

    # A report keeps the numbers of the other networks.
    area.get_by_label("Group by").select_option("pathway")
    area.get_by_role("button", name="Add to report").click()
    page.get_by_role("tab", name="Report").click()
    figure = page.locator('.report-chart[data-view="years"]')
    expect(figure.get_by_role("img", name=re.compile("^late, "))).to_have_count(2)
    expect(figure.locator(".year-panels svg")).to_have_count(1)
    # It is as wide as its place.
    last = figure.locator("svg text", has_text="2040")
    expect(last).to_be_visible()
    fits = "s => s.scrollWidth <= s.clientWidth"
    eventually(page, lambda: figure.locator(".year-panels").evaluate(fits), True)


def test_a_sankey_diagram_has_the_flows(server: Any, page: Page) -> None:
    n = pypsa.Network(snapshots=[0, 1])
    for name, color in {"AC": "#e0b11e", "gas": "#c75a2b", "H2": "#b054a8"}.items():
        n.add("Carrier", name, color=color)
        n.add("Bus", name, carrier=name)
    n.add("Carrier", ["wind", "electrolysis", "turbine", "tank"])
    n.add("Generator", "gas field", bus="gas", carrier="gas", p_nom=900)
    wind = pd.Series([1.0, 0.0], n.snapshots)
    n.add("Generator", "wind", bus="AC", carrier="wind", p_nom=300, p_max_pu=wind)
    ends = {"plant": ("gas", "AC", "gas", 0.5), "cell": ("AC", "H2", "electrolysis", 1)}
    ends["turbine"] = ("H2", "AC", "turbine", 0.5)
    for name, (start, end, carrier, rate) in ends.items():
        about = {"carrier": carrier, "efficiency": rate, "p_nom": 900}
        # Gas is dear, so that hydrogen gives power, too.
        cost = 99 if name == "plant" else 1
        n.add("Link", name, bus0=start, bus1=end, **about, marginal_cost=cost)
    n.add("Store", "tank", bus="H2", carrier="tank", e_nom=100)
    n.add("Load", "town", bus="AC", p_set=100)
    n.add("Load", "factory", bus="H2", p_set=pd.Series([50.0, 0.0], n.snapshots))
    n.optimize(log_to_console=False)
    in_thread(server.session.add_network, n, None)
    show = partial(in_thread, use_tool, server)
    show("show_statistics", metric="supply")
    area = page.get_by_role("region", name="Statistics", exact=True)
    option = area.get_by_label("Chart", exact=True).locator("option", has_text="Sankey")
    expect(option).to_be_disabled()
    area.get_by_role("button", name="Energy balance").click()
    area.get_by_label("Chart", exact=True).select_option("Sankey diagram")
    chart = area.get_by_role("group", name="Energy flows")
    expect(chart.get_by_role("img", name="wind to AC: 250 MWh")).to_be_visible()
    # 100 MWh of hydrogen wait in the tank for the hour without wind.
    expect(chart.get_by_role("img", name="turbine to AC: 50.0 MWh")).to_be_visible()
    expect(chart.get_by_role("img", name="turbine to Losses: 50.0 MWh")).to_be_visible()

    # A node selects what is behind it. The chart stays.
    chart.get_by_role("button", name="gas (Link)").click()
    eventually(page, lambda: [r["name"] for r in server.session.selection], ["plant"])
    expect(chart.get_by_role("button", name="wind")).to_be_visible()

    area.get_by_role("button", name="Add to report").click()
    page.get_by_role("tab", name="Report").click()
    figure = page.locator('.report-chart[data-view="sankey"]')
    expect(figure.get_by_role("img", name="wind to AC: 250 MWh")).to_be_visible()
