"""The overview of the results, and what explains them."""

import re
from functools import partial
from typing import Any

import pypsa
import pytest
from gui_parts import (
    BREMEN,
    MUNICH,
    add,
    draw_as,
    eventually,
    fold_of,
    in_thread,
    listed,
    map_view,
    schematic,
    title,
    use_tool,
)
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_optimize_and_explain_the_results(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Analyze").click()
    expect(page.get_by_text("No results yet")).to_be_visible()
    page.get_by_role("main").get_by_role("button", name="Optimize", exact=True).click()
    expect(page.locator(".run")).to_contain_text("Solved", timeout=60_000)

    expect(page.get_by_text("Total cost")).to_be_visible()
    page.get_by_role("button", name="By technology").click()
    page.get_by_role("row", name="gas Generator").get_by_role("button").click()
    expect(title(page)).to_have_text("Frankfurt gas and Munich gas")

    # The numbers of one component, and beside them its values over time.
    page.get_by_role("button", name="Show the whole network").click()
    page.get_by_role("button", name="By component").click()
    page.get_by_role("row", name="Munich battery").get_by_role("button").click()
    explain = page.get_by_role("button", name="Explain", exact=True)
    explain.click()
    expect(page.get_by_role("img", name="Stored energy")).to_be_visible()
    explain.click()
    expect(page.get_by_role("img", name="Stored energy")).to_have_count(0)

    page.get_by_role("button", name="Over time", exact=True).click()
    chart = page.get_by_role("img", name="Supply and demand")
    expect(chart.locator(".area").first).to_be_visible()
    schematic(page).get_by_text("Hannover", exact=True).click()
    expect(page.get_by_role("cell", name="Net import")).to_be_visible()


def test_the_overview_follows_the_selection(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    page.get_by_role("tab", name="Analyze").click()
    panel = page.locator(".overview")
    key = panel.locator(".key")
    expect(panel.get_by_text("Whole network", exact=True)).to_be_visible()
    expect(key.get_by_role("cell", name="lignite")).to_be_visible()

    # A bus stands for everything at it, in the numbers and in the drawing.
    listed(page, "Bus", "Munich").click()
    expect(panel.get_by_text("Munich", exact=True)).to_be_visible()
    expect(key.get_by_role("cell", name="solar")).to_be_visible()
    expect(key.get_by_role("cell", name="Net import")).to_be_visible()
    expect(key.get_by_role("cell", name="lignite")).to_have_count(0)
    card = schematic(page).locator(".bus-card").filter(has_text="Munich solar")
    expect(card.locator('[data-faded="true"]')).to_have_count(0)
    berlin = schematic(page).locator(".bus-card").filter(has_text="Berlin lignite")
    expect(berlin).to_have_attribute("data-faded", "true")

    # So do the tables, and a group has its name.
    panel.get_by_role("button", name="By component").click()
    expect(panel.get_by_role("row", name="Munich gas")).to_be_visible()
    expect(panel.get_by_role("row", name="Berlin lignite")).to_have_count(0)
    in_thread(
        use_tool, server, "select", groups=[{"group": "carrier", "label": "lignite"}]
    )
    expect(panel.get_by_text("lignite", exact=True)).to_be_visible()
    expect(panel.get_by_role("row", name="Berlin lignite")).to_be_visible()
    panel.get_by_role("button", name="By technology").click()
    expect(panel.locator("tbody tr")).to_have_count(1)

    # The agent hears what the chart shows.
    panel.get_by_role("button", name="Over time").click()
    page.wait_for_timeout(500)
    assert server.session.view["overview"] == {
        "view": "time",
        "span": "All",
        "explained": False,
        "all_prices": False,
    }

    # The results know what was at a bus when they were found.
    listed(page, "Bus", "Munich").click()
    panel.get_by_role("button", name="By component").click()
    server.session.preview = False
    gas = {"type": "Generator", "name": "Munich gas"}
    moved = gas | {"values": {"bus": "Berlin"}}
    in_thread(use_tool, server, "update_components", components=[moved])
    expect(page.get_by_role("tab", name="Analyze")).to_contain_text("outdated")
    expect(panel.get_by_role("row", name="Munich gas")).to_be_visible()

    # What has no numbers says why.
    panel.get_by_role("button", name="Over time").click()
    listed(page, "Line", "Berlin-Munich").click()
    expect(panel.get_by_text("only pass energy on")).to_be_visible()
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    listed(page, "Bus", "Bremen").click()
    expect(panel.get_by_text("Bremen is not part of these results")).to_be_visible()

    page.get_by_role("button", name="Show the whole network").click()
    expect(key.get_by_role("cell", name="lignite")).to_be_visible()


def test_inputs_and_results_are_apart(server: Any, page: Page) -> None:
    results = page.get_by_role("tab", name="Analyze")
    legend = page.get_by_text("Highest loading")
    draw_as(page, "Map")
    page.get_by_role("button", name="Optimize", exact=True).click()
    # A run does not take the user away, but says that there is something new.
    expect(results.get_by_role("img", name="new")).to_be_visible(timeout=60_000)
    expect(page.get_by_role("tab", name="Prepare")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(map_view(page)).to_be_visible()
    expect(legend).to_have_count(0)
    expect(page.get_by_role("slider", name="Snapshot")).to_have_count(0)

    results.click()
    expect(results.get_by_role("img", name="new")).to_have_count(0)
    expect(legend).to_be_visible()
    # It draws the network like the last view of the network, or as the user likes.
    expect(page.get_by_role("region", name="Map").first).to_be_visible()
    draw_as(page, "Schematic")
    expect(schematic(page)).to_be_visible()

    # An edit makes the results outdated, which is said once.
    schematic(page).get_by_role("button", name="Berlin lignite").click()
    page.get_by_role("button", name="Edit the selection").click()
    page.get_by_label("p_nom of Berlin lignite", exact=True).fill("2000")
    page.keyboard.press("Enter")
    expect(results).to_contain_text("outdated")

    # Each group remembers its view, and both draw the network in the same way.
    page.get_by_role("tab", name="Overview").click()
    expect(schematic(page)).to_be_visible()
    page.get_by_role("tab", name="Components").click()
    results.click()
    expect(page.get_by_role("img", name="Supply and demand")).to_be_visible()
    # New components belong to the input.
    add(page, "Line")
    expect(page.get_by_role("tab", name="Overview")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(schematic(page)).to_be_visible()


def test_the_overview_of_the_inputs(server: Any, page: Page) -> None:
    overview = page.get_by_role("region", name="Overview of the inputs")
    expect(overview.get_by_text("Whole network")).to_be_visible()
    capacity = overview.locator("div").filter(
        has=page.get_by_text("Generators", exact=True)
    )
    expect(capacity.last).to_contain_text("21.0 GW")
    technologies = overview.get_by_role("table", name="Technologies")
    expect(technologies.get_by_role("row", name="lignite")).to_contain_text("5,500 MW")

    # It follows the selection and each edit, also those of the agent.
    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(overview.get_by_text("Munich", exact=True)).to_be_visible()
    expect(technologies.get_by_role("row", name="lignite")).to_have_count(0)
    gas = {"type": "Generator", "name": "Munich gas"}
    larger = gas | {"values": {"p_nom": 1234}}
    in_thread(use_tool, server, "update_components", components=[larger])
    row = technologies.get_by_role("row", name="gas")
    expect(row).to_contain_text("1,234 MW")
    # Only what is in the selection.
    row.get_by_role("button").click()
    eventually(page, lambda: server.session.selection, [gas])
    page.get_by_role("button", name="Show the whole network").click()
    eventually(page, lambda: server.session.selection, [])

    # A carrier stands for all that has it.
    carrier = {"type": "Carrier", "name": "lignite"}
    in_thread(use_tool, server, "select", components=[carrier])
    expect(technologies.get_by_role("row", name="wind")).to_have_count(0)
    technologies.get_by_role("row", name="lignite").get_by_role("button").click()
    plants = [
        {"type": "Generator", "name": f"{city} lignite"}
        for city in ("Berlin", "Cologne")
    ]
    eventually(page, lambda: server.session.selection, plants)
    page.get_by_role("button", name="Show the whole network").click()
    eventually(page, lambda: server.session.selection, [])

    overview.get_by_role("button", name="8 lines", exact=True).click()
    expect(page.get_by_role("tab", name="Components")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(page.get_by_label("Component type")).to_have_value("Line")


def test_a_failed_run_opens_the_solver_log(server: Any, page: Page) -> None:
    plants = list(server.session.network.generators.index)
    change = [{"type": "Generator", "name": n, "values": {"p_nom": 0}} for n in plants]
    in_thread(use_tool, server, "update_components", components=change)
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(page.locator(".run.failed")).to_be_visible(timeout=60_000)
    expect(page.get_by_role("tab", name="Solver")).to_have_attribute(
        "aria-selected", "true"
    )


def test_output_says_why_a_run_failed(server: Any, page: Page) -> None:
    load = [{"type": "Load", "name": "Berlin load", "values": {"p_set": 1e6}}]
    in_thread(use_tool, server, "update_components", components=load)
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(page.locator(".run.failed")).to_be_visible(timeout=60_000)
    page.get_by_role("tab", name="Analyze").click()
    failed = page.get_by_role("region", name="The last run failed")
    expect(failed).to_contain_text("cannot be met at the same time")
    causes = failed.get_by_role("region", name="This may be the cause")
    expect(causes).to_contain_text("Berlin needs")
    causes.get_by_role("button", name="Select Berlin").click()
    eventually(page, lambda: [x["name"] for x in server.session.selection], ["Berlin"])


def test_a_new_run_says_what_has_changed(server: Any, page: Page) -> None:
    optimize = page.get_by_role("banner").get_by_role(
        "button", name="Optimize", exact=True
    )
    optimize.click()
    # The view stays, and one click leads to the results.
    page.get_by_role("button", name="Show the results").click(timeout=60_000)
    main = page.get_by_role("main")
    expect(main.get_by_text("Demand in 24 h")).to_be_visible()
    expect(main.get_by_text("Keep that run")).to_have_count(0)

    main.get_by_role("button", name="currency not set").click()
    page.get_by_label("Currency", exact=True).fill("EUR")
    page.keyboard.press("Enter")
    expect(main.get_by_text("EUR per MWh").first).to_be_visible()

    lignite = {"type": "Generator", "name": "Berlin lignite"}
    change = [{**lignite, "values": {"marginal_cost": 60}}]
    in_thread(use_tool, server, "update_components", components=change)
    expect(main.get_by_role("note")).to_contain_text("from before your last changes")
    expect(page.locator(".run.outdated")).to_be_visible()
    main.get_by_role("button", name="Optimize again").click()
    expect(main.locator(".change").first).to_have_text(
        re.compile(r"^\+.*%$"), timeout=60_000
    )
    expect(main.get_by_role("note")).to_have_count(0)
    main.get_by_role("button", name="Keep that run as a case").click()
    main.get_by_role("button", name=re.compile("^Compare with")).click()
    expect(page.get_by_role("tab", name="Statistics")).to_have_attribute(
        "aria-selected", "true"
    )
    reference = page.get_by_label("Compared with")
    expect(reference.locator("option:checked")).to_contain_text("run at")
    reference.select_option(index=0)
    eventually(
        page,
        lambda: server.session.cases.reference,
        server.session.document.id,
    )


def test_the_time_slider_moves_the_dispatch(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Analyze").click()
    expect(page.get_by_role("slider", name="Snapshot")).to_have_count(0)
    page.get_by_role("banner").get_by_role(
        "button", name="Optimize", exact=True
    ).click()
    slider = page.get_by_role("slider", name="Snapshot")
    expect(slider).to_have_attribute("aria-valuetext", "Whole period", timeout=60_000)
    light = page.locator(".time-bar .light")
    expect(light).to_have_count(0)
    expect(page.locator("header .logo")).to_have_attribute("data-mood", "glad")
    # Lines get their direction from the flow, so they have none before.
    line = schematic(page).get_by_role("group", name="Line Berlin-Munich")
    ends = line.locator("[marker-start], [marker-end]")
    expect(ends).to_have_count(0)

    slider.fill("3")
    expect(light).to_have_attribute("data-light", "night")
    slider.fill("14")
    expect(slider).to_have_attribute("aria-valuetext", re.compile("14:00"))
    expect(ends).to_have_count(1)
    expect(light).to_have_attribute("data-light", "day")
    chart = page.get_by_role("img", name="Supply and demand")
    box = chart.bounding_box()
    assert box
    chart.click(position={"x": box["width"] - 14, "y": 40})
    expect(slider).to_have_value("23")

    # From the last snapshot it starts again at the first one.
    page.get_by_role("button", name="Play").click()
    expect(slider).to_have_value(re.compile(r"^[1-9]$"))
    page.get_by_role("button", name="Pause").click()
    page.get_by_role("button", name="Show whole period").click()
    expect(ends).to_have_count(0)


def test_explain_what_drives_a_result(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    page.get_by_role("tab", name="Analyze").click()
    chart = page.get_by_role("img", name="Price, per MWh")
    chart.click(position={"x": 60, "y": 20})
    page.get_by_role("button", name="Explain", exact=True).click()
    panel = page.locator(".explain")
    expect(panel).to_contain_text("06-01 00:00")
    expect(panel).to_contain_text("What drives the results")

    # It follows what the user selects and the time.
    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(panel).to_contain_text("Price in Munich")
    page.get_by_role("slider", name="Snapshot").fill("16")
    expect(panel).to_contain_text("06-01 16:00")

    # The parts add up to the price that the overview shows.
    row = panel.get_by_role("row", name="Berlin lignite")
    expect(row).to_contain_text("45.00")

    # A name leads to the component, and Back returns.
    row.get_by_role("button", name="Berlin lignite").click()
    lignite = {"type": "Generator", "name": "Berlin lignite"}
    eventually(page, lambda: server.session.selection, [lignite])
    expect(panel).to_contain_text("What drives Berlin lignite")
    panel.get_by_role("button", name="Back", exact=True).click()
    eventually(page, lambda: server.session.selection, [MUNICH])

    # The agent gets the question, and what it is about stays beside the answer.
    question = "What drives the price of Munich at 06-01 16:00?"
    panel.get_by_role("button", name="Ask the agent").click()
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text("Selected in the GUI: ")
    expect(chat.get_by_text(question).first).to_be_visible()
    expect(panel).to_contain_text("Price in Munich")

    # The agent opens and folds it, and knows if it is there.
    told = lambda: server.session.view["overview"]["explained"]  # noqa: E731
    in_thread(use_tool, server, "show_overview", explained=False)
    expect(panel).to_have_count(0)
    eventually(page, told, False)
    in_thread(use_tool, server, "show_overview", explained=True, snapshot=16)
    expect(panel).to_contain_text("Price in Munich")
    eventually(page, told, True)


def test_many_prices_are_a_short_list_that_opens(server: Any, page: Page) -> None:
    n = pypsa.Network(snapshots=["now"])
    # The names are not in the order of the money: h has the most, and a the least.
    kinds = list("abcdefgh")
    n.add("Bus", kinds, carrier=kinds)
    n.add("Generator", kinds, suffix=" plant", bus=kinds, p_nom=9, marginal_cost=2)
    n.add("Load", kinds, suffix=" load", bus=kinds, p_set=range(1, 9))
    server.session.replace_network(n, None)
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    page.get_by_role("tab", name="Analyze").click()
    facts = page.locator(".overview dl")
    others = page.get_by_role("list", name="Other mean prices")
    told = lambda: server.session.view["overview"]["all_prices"]  # noqa: E731
    main = [f"Mean price, {kind}" for kind in "hgfed"]
    expect(facts.get_by_text("Mean price, ")).to_have_text(main)
    expect(others).to_have_count(0)

    facts.get_by_role("button", name="Show 3 more").click()
    expect(others.locator("li > :first-child")).to_have_text(list("abc"))
    expect(others.get_by_role("listitem").first).to_contain_text("2.00 per MWh")
    eventually(page, told, True)

    # The agent does the same, and leaves it as it is if it asks for something else.
    in_thread(use_tool, server, "show_overview", view="technologies")
    expect(page.get_by_role("row", name="Technology")).to_be_visible()
    expect(others).to_be_visible()
    in_thread(use_tool, server, "show_overview", all_prices=False)
    expect(others).to_have_count(0)
    eventually(page, told, False)
    in_thread(use_tool, server, "show_overview", all_prices=True)
    expect(others).to_be_visible()
    facts.get_by_role("button", name="Show fewer").click()
    expect(others).to_have_count(0)

    # One bus has one price, and nothing to open.
    in_thread(use_tool, server, "select", components=[{"type": "Bus", "name": "a"}])
    expect(facts.get_by_text("Mean price", exact=True)).to_be_visible()
    more = facts.get_by_role("button", name="Show")
    expect(more).to_have_count(0)

    # A run with whole units has no prices, and says so once.
    n = pypsa.Network(snapshots=["now"])
    n.add("Bus", kinds, carrier=kinds)
    n.add("Generator", kinds, suffix=" plant", bus=kinds, p_nom=9, marginal_cost=2)
    n.generators["committable"] = True
    n.add("Load", kinds, suffix=" load", bus=kinds, p_set=1)
    server.session.replace_network(n, None)
    in_thread(use_tool, server, "get_state")
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    expect(facts.get_by_text("Mean price")).to_have_text(["Mean prices"])
    expect(facts).to_contain_text("unknown with whole units")
    expect(more).to_have_count(0)


def test_another_network_shows_its_own_results(server: Any, page: Page) -> None:
    heat = pypsa.Network(snapshots=["now"])
    heat.add("Bus", ["power", "warmth"], carrier=["AC", "heat"])
    heat.add(
        "Generator", "boiler", bus="warmth", carrier="boiler", p_nom=9, marginal_cost=1
    )
    heat.add("Load", ["town", "homes"], bus=["power", "warmth"], p_set=[5, 4])
    heat.add("Generator", "gas", bus="power", carrier="gas", p_nom=9, marginal_cost=1)
    power = pypsa.Network(snapshots=range(6))
    power.add("Bus", "power", carrier="AC")
    power.add("Load", "town", bus="power", p_set=5)
    power.add(
        "Generator",
        "coal",
        bus="power",
        carrier="coal",
        p_nom=9,
        marginal_cost=1,
        committable=True,
    )
    for name, n in {"heat": heat, "power": power}.items():
        n.optimize(solver_name="highs")
        n.export_to_netcdf(server.session.workspace / f"{name}.nc")

    in_thread(use_tool, server, "load_network", path="heat.nc")
    page.get_by_role("tab", name="Analyze").click()
    # The chart has the main energy carrier, and says how to see another one.
    overview = page.locator(".overview")
    only = overview.get_by_text("Shows only AC. To see heat, select it")
    expect(only).to_be_visible()
    expect(overview.get_by_role("cell", name="boiler")).to_have_count(0)
    tree = fold_of(page, "Energy carrier")
    tree.get_by_role("button", name="heat", exact=True).click()
    expect(overview.get_by_role("cell", name="boiler")).to_be_visible()
    expect(only).to_have_count(0)
    # Of a selection, only the statistics have all of it.
    in_thread(
        use_tool,
        server,
        "select",
        components=[{"type": "Bus", "name": name} for name in ("power", "warmth")],
    )
    expect(overview.get_by_text("Shows only AC. Statistics has heat")).to_be_visible()
    # With one snapshot there is no time to choose, but the area is visible.
    expect(page.get_by_role("slider", name="Snapshot")).to_have_count(0)
    area = page.get_by_role("img", name="Supply and demand").locator(".area")
    box = area.bounding_box()
    assert box and box["width"] > 100

    in_thread(use_tool, server, "load_network", path="power.nc")
    expect(page.get_by_role("cell", name="coal")).to_be_visible()
    expect(page.get_by_text("A run finds no prices")).to_be_visible()
    expect(page.get_by_role("cell", name="boiler")).to_have_count(0)
    expect(page.get_by_role("group", name="Time span")).to_have_count(0)
    page.get_by_role("button", name="By technology").click()
    expect(page.get_by_text("with whole units")).to_be_visible()
    expect(page.get_by_role("row", name="coal Generator")).to_be_visible()


def test_arrows_move_with_the_flow_until_someone_stops_them(
    server: Any, page: Page
) -> None:
    show = partial(in_thread, use_tool, server)
    told = lambda: server.session.view["time"]["moving_arrows"]  # noqa: E731

    def is_moving() -> bool:
        before = map_view(page).screenshot()
        page.wait_for_timeout(700)
        return bool(map_view(page).screenshot() != before)

    show("optimize")
    show("get_state", wait=50)
    show("show_overview", drawing="map")
    button = page.get_by_role("button", name="Moving arrows")
    # The whole period has no direction.
    expect(page.locator(".time-bar .time")).to_have_text("Whole period")
    expect(button).to_have_count(0)

    show("show_overview", snapshot=7)
    expect(button).to_have_attribute("aria-pressed", "true")
    eventually(page, is_moving, True)
    button.click()
    eventually(page, told, False)
    eventually(page, is_moving, False)

    # The agent does the same, and all else stays.
    page.get_by_role("button", name="By technology").click()
    show("play_results", moving_arrows=True)
    expect(button).to_have_attribute("aria-pressed", "true")
    eventually(page, told, True)
    eventually(page, is_moving, True)
    expect(page.get_by_label("Snapshot", exact=True)).to_have_value("7")
    expect(page.get_by_role("row", name="Technology")).to_be_visible()
    show("play_results", moving_arrows=False)
    expect(button).to_have_attribute("aria-pressed", "false")
    eventually(page, is_moving, False)

    # Statistics has the same time, but no map. The agent does not leave it for that.
    show("show_statistics", metric="energy_balance", chart="time")
    expect(page.locator(".time-bar .time")).to_be_visible()
    expect(button).to_have_count(0)
    show("play_results", moving_arrows=True)
    eventually(page, told, True)
    expect(page.get_by_role("tab", name="Statistics")).to_have_attribute(
        "aria-selected", "true"
    )

    # The schematic has its own arrows, which never move.
    show("show_overview", snapshot=8, drawing="schematic")
    expect(schematic(page)).to_be_visible()
    expect(button).to_have_count(0)


def test_the_chosen_hour_stays_after_another_run(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_overview", snapshot=7)
    snapshot = page.get_by_label("Snapshot", exact=True)
    expect(snapshot).to_have_value("7")
    show("change_many", type="Load", attribute="p_set", change="multiply", value=0.9)
    show("optimize")
    show("get_state", wait=50)
    page.wait_for_timeout(1000)
    expect(snapshot).to_have_value("7")
    eventually(page, lambda: server.session.view["time"]["snapshot"], 7)


def test_the_explanation_names_each_component_once(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_overview", explained=True)
    answer = page.get_by_role("region", name="Explanation").locator("div").first
    titles = answer.get_by_role("heading", level=3)

    # One title for why it runs as it does and why it has its capacity.
    store = {"type": "Store", "name": "Hamburg storage tank"}
    lignite = {"type": "Generator", "name": "Berlin lignite"}
    show("select", components=[store, lignite])
    expect(titles.filter(has_text=store["name"])).to_have_text([store["name"]])
    expect(titles.filter(has_text=lignite["name"])).to_have_text([lignite["name"]])
    expect(answer).to_contain_text("above its operating cost")

    # The heading names a single one already.
    show("select", components=[store])
    expect(answer).to_contain_text(f"What drives {store['name']}")
    expect(titles.filter(has_text=store["name"])).to_have_count(0)
    expect(answer).to_contain_text(f"{store['name']} gives")


def test_the_explanation_leaves_room_for_the_chart(server: Any, page: Page) -> None:
    page.set_viewport_size({"width": 1440, "height": 900})
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("show_overview", explained=True, components=[MUNICH])
    for part in (
        page.get_by_role("region", name="Explanation"),
        page.get_by_role("img", name=re.compile("Supply and demand")),
    ):
        expect(part).to_be_in_viewport(ratio=0.95)

    # The bar below the network moves, also with keys and by the agent.
    drawing = page.locator(".drawing")
    height = lambda: drawing.bounding_box()["height"]  # noqa: E731
    before = height()
    bar = page.get_by_role("separator", name="Height of the network")
    box = bar.bounding_box()
    assert box
    page.mouse.move(box["x"] + 100, box["y"] + 3)
    page.mouse.down()
    page.mouse.move(box["x"] + 100, box["y"] + 83)
    page.mouse.up()
    assert height() == pytest.approx(before + 80, abs=8)
    bar.press("ArrowUp")
    assert height() < before + 75
    show("open_panel", panel="overview", drawing_share=0.7)
    eventually(page, lambda: server.session.view["drawing_share"], 0.7)
    assert height() > before + 80
    bar.dblclick()
    assert height() == pytest.approx(before, abs=2)
    for back in (
        lambda: bar.press("Enter"),
        lambda: show("open_panel", panel="overview", drawing_share="usual"),
    ):
        show("open_panel", panel="overview", drawing_share=0.7)
        eventually(page, lambda: server.session.view["drawing_share"], 0.7)
        back()
        eventually(page, lambda: server.session.view["drawing_share"], "usual")
        assert height() == pytest.approx(before, abs=2)

    # In a low window, it does not jump either.
    page.set_viewport_size({"width": 1300, "height": 480})
    page.wait_for_timeout(300)
    bar.scroll_into_view_if_needed()
    before = height()
    share = lambda: int(bar.get_attribute("aria-valuenow") or 0)  # noqa: E731
    below = page.locator(".views.below").bounding_box()
    assert below
    expected = 100 * before / (before + below["height"])
    eventually(page, lambda: abs(share() - expected) <= 1, True)
    box = bar.bounding_box()
    assert box
    page.mouse.move(box["x"] + 100, box["y"] + 3)
    page.mouse.down()
    page.mouse.move(box["x"] + 100, box["y"] - 7)
    page.mouse.up()
    assert height() == pytest.approx(before - 10, abs=3)
    bar.dblclick()
    bar.press("ArrowDown")
    assert height() >= before
