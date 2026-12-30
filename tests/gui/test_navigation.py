"""The panel on the left, and the line that says what each view shows."""

import re
from functools import partial
from typing import Any

import pytest
from gui_parts import (
    MUNICH,
    eventually,
    explorer,
    fold_of,
    in_thread,
    listed,
    map_view,
    new,
    palette,
    scope,
    show_list,
    use_tool,
)
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def left(server: Any) -> Any:
    return server.session.view.get("left")


def test_the_panel_on_the_left_folds(server: Any, page: Page) -> None:
    strip = page.get_by_role("toolbar", name="Panel on the left")
    expect(explorer(page)).to_be_visible()
    page.get_by_role("button", name="Fold the panel on the left").click()
    expect(explorer(page)).to_be_hidden()
    expect(strip).to_be_visible()
    # The cursor moves to the button that undoes it.
    opens = strip.get_by_role("button", name="Open")
    expect(opens).to_be_focused()
    page.keyboard.press("Enter")
    folds = page.get_by_role("button", name="Fold the panel on the left")
    expect(folds).to_be_focused()
    page.keyboard.press("Control+b")
    expect(opens).to_be_focused()
    # It stays like that in this browser.
    page.reload()
    expect(strip).to_be_visible()

    # What its commands open does not need the panel.
    for command, dialog in [
        ("Add group", "New group"),
        ("Scenarios and investment", "Scenarios and periods"),
    ]:
        page.keyboard.press("Control+k")
        palette(page).get_by_role("combobox").fill(command)
        page.keyboard.press("Enter")
        expect(page.get_by_role("dialog", name=dialog)).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)

    strip.get_by_role("button", name="Cases").click()
    expect(page.locator(".networks .network")).to_be_focused()
    page.keyboard.press("Control+b")
    expect(strip).to_be_visible()
    strip.get_by_role("button", name="Network").click()
    expect(
        explorer(page).get_by_role("button", name="Groups", exact=True)
    ).to_be_focused()
    page.keyboard.press("Control+b")
    page.keyboard.press("Control+f")
    expect(page.get_by_label("Find a component")).to_be_focused()


def test_the_agent_uses_the_panel_on_the_left(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server, "open_panel")
    show(panel="component_lists")
    expect(fold_of(page, "Bus")).to_be_visible()
    wanted = {"list": "component_lists", "size": "normal", "width": "usual"}
    eventually(page, lambda: left(server), wanted)
    show(panel="cases", size="folded")
    expect(explorer(page)).to_be_hidden()
    eventually(page, lambda: left(server), wanted | {"size": "folded"})
    show(panel="groups")
    expect(fold_of(page, "Technology")).to_be_visible()
    expect(explorer(page).get_by_role("region", name="Bus")).to_have_count(0)


def test_one_list_at_a_time_but_find_looks_in_both(page: Page) -> None:
    lists = explorer(page).get_by_role("group", name="Lists")
    expect(explorer(page).get_by_role("region", name="Bus")).to_have_count(0)
    page.get_by_label("Find a component").fill("lignite")
    for region in ("Groups", "Components"):
        expect(
            explorer(page).get_by_role("region", name=region, exact=True)
        ).to_be_visible()
    explorer(page).get_by_role("button", name="Berlin lignite").click()
    page.get_by_label("Find a component").fill("")
    # Something is selected in the list that is not shown.
    mark = lists.get_by_role("img", name="has the selection")
    expect(mark).to_be_visible()
    show_list(page, "Components")
    expect(mark).to_have_count(0)
    # A list that the user closes stays closed.
    toggle = fold_of(page, "Generator").locator(".toggle")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    toggle.click()
    show_list(page, "Groups")
    show_list(page, "Components")
    expect(toggle).to_have_attribute("aria-expanded", "false")


def test_the_mark_leads_to_the_list_with_the_selection(server: Any, page: Page) -> None:
    mark = explorer(page).get_by_role("img", name="has the selection")
    show_list(page, "Components")
    carrier = {"type": "Carrier", "name": "lignite"}
    in_thread(use_tool, server, "select", components=[carrier])
    expect(mark).to_be_visible()
    show_list(page, "Groups")
    expect(mark).to_have_count(0)


def test_each_view_says_what_it_shows(server: Any, page: Page) -> None:
    line = scope(page)
    everything = line.get_by_role("button", name="Show the whole network")
    expect(line).to_contain_text("Six German cities")
    expect(line).to_contain_text("Whole network")
    in_thread(use_tool, server, "select", components=[MUNICH])
    for tab in ("Overview", "Statistics"):
        page.get_by_role("tab", name=tab, exact=True).click()
        expect(line).to_contain_text("Munich")
    # These are about all of it, and the selection stays.
    for tab in ("Components", "Composites", "Optimization"):
        page.get_by_role("tab", name=tab, exact=True).click()
        expect(line).to_contain_text("Whole network")
    expect(line).to_contain_text("always about the whole network")
    assert server.session.selection == [MUNICH]
    page.get_by_role("tab", name="Overview").click()
    everything.press("Enter")
    expect(line.get_by_role("button", name="Six German cities")).to_be_focused()
    expect(line).to_contain_text("Whole network")
    eventually(page, lambda: server.session.selection, [])

    # Only the statistics compare, and the others say so.
    in_thread(use_tool, server, "duplicate_network", name="Copy")
    ids = [network["id"] for network in server.session.summary(0)["networks"]]
    in_thread(use_tool, server, "show_cases", networks=ids)
    line.get_by_role("button", name="Compare the cases").click()
    tab = page.get_by_role("tab", name="Statistics")
    expect(tab).to_have_attribute("aria-selected", "true")
    expect(line).to_contain_text("Six German cities, Copy")
    # What it says about a view matters more than the comparison.
    page.get_by_role("tab", name="Optimization").click()
    expect(line).to_contain_text("always about the whole network")
    expect(line.get_by_role("button", name="Compare the cases")).to_have_count(0)


def test_the_table_follows_the_lists(page: Page) -> None:
    page.get_by_role("tab", name="Components", exact=True).click()
    kind = page.get_by_label("Component type")
    expect(kind).to_have_value("Line")
    fold_of(page, "Generator").locator(".toggle").click()
    expect(kind).to_have_value("Generator")
    listed(page, "Load", "Munich load").click()
    expect(kind).to_have_value("Load")
    # Another one of the type that was selected last counts, too.
    fold_of(page, "Generator").locator(".toggle").click()
    expect(kind).to_have_value("Generator")
    listed(page, "Load", "Berlin load").click()
    expect(kind).to_have_value("Load")


def test_a_limit_for_co2_is_easy_to_find(server: Any, page: Page) -> None:
    page.keyboard.press("Control+k")
    palette(page).get_by_role("combobox").fill("emission")
    page.keyboard.press("Enter")
    form = page.get_by_role("form", name="New CO2 limit")
    amount = form.get_by_label("At most")
    expect(amount).to_be_focused()
    page.keyboard.type("5000")
    # A limit counts nothing as long as no fuel has emissions.
    expect(form).to_contain_text("Nothing emits CO2 yet")
    form.get_by_role("button", name="Use typical values for gas, lignite").click()
    expect(form.get_by_label("lignite")).to_have_value("0.407")
    form.get_by_label("gas").fill("0.2")
    form.get_by_role("button", name="Add the limit").click()

    def limits() -> Any:
        # A new one has no values yet while the action still runs.
        with server.session.lock:
            return server.session.network.global_constraints.copy()

    eventually(page, lambda: list(limits().index), ["CO2 limit"])
    row = limits().loc["CO2 limit"]
    assert (row.sense, row.constant, row.carrier_attribute) == (
        "<=",
        5000,
        "co2_emissions",
    )

    def factors() -> dict[str, float]:
        found = server.session.network.carriers.co2_emissions
        return dict(found[found > 0])

    # The same action adds the limit first, and then changes the fuels.
    eventually(page, factors, {"gas": 0.2, "lignite": 0.407})

    entry = page.get_by_role("region", name="Limits").get_by_role(
        "button", name="CO2 limit"
    )
    expect(entry).to_contain_text("5,000")
    entry.click()
    expect(page.get_by_label("Component type")).to_have_value("GlobalConstraint")

    # The limit and the factors were one step.
    page.get_by_role("button", name="Undo", exact=True).click()
    eventually(page, lambda: len(limits()), 0)
    assert not server.session.network.carriers.co2_emissions.any()


def test_a_store_of_co2_counts_instead_of_the_fuels(server: Any, page: Page) -> None:
    air = {"bus": "air", "carrier": "co2"}
    made = [
        {"type": "Carrier", "name": "co2"},
        {"type": "Bus", "name": "air", "values": {"carrier": "co2"}},
        {"type": "Store", "name": "air", "values": {**air, "e_nom": 1e9}},
        {
            "type": "Link",
            "name": "plant",
            "values": {"bus0": "Munich", "bus1": "Berlin", "bus2": "air"},
        },
    ]
    in_thread(use_tool, server, "set_preview", on=False)
    in_thread(use_tool, server, "create_components", components=made)
    page.keyboard.press("Control+k")
    palette(page).get_by_role("combobox").fill("emission")
    page.keyboard.press("Enter")
    form = page.get_by_role("form", name="New CO2 limit")
    # Only the names say what the store is for, so the fuels are there, too.
    expect(form).to_contain_text("This network has stores for CO2 (co2)")
    expect(form.get_by_label("lignite")).to_be_visible()
    expect(form.get_by_role("button", name="Use typical values")).to_have_count(0)
    form.get_by_role("button", name="Cancel").click()
    counted = {"type": "Carrier", "name": "co2", "values": {"co2_emissions": -1.0}}
    in_thread(use_tool, server, "update_components", components=[counted])
    page.get_by_role("button", name="New limit").click()
    expect(form.get_by_label("co2", exact=True)).to_have_value("-1")
    # Lignite does not bring its CO2 to the store, so it can still have a value.
    expect(form.get_by_label("lignite")).to_be_visible()
    source = {"bus": "bog", "carrier": "peat"}
    ends = {"bus0": "bog", "bus1": "Munich", "bus2": "air"}
    peat = [
        {"type": "Bus", "name": "bog"},
        {"type": "Generator", "name": "peat", "values": source},
        {"type": "Link", "name": "stove", "values": ends},
    ]
    in_thread(use_tool, server, "create_components", components=peat)
    expect(form).to_contain_text("peat would count twice, so it is not listed")
    expect(form.get_by_label("peat")).to_have_count(0)


def test_what_is_typed_for_a_limit_stays(server: Any, page: Page) -> None:
    page.keyboard.press("Control+k")
    palette(page).get_by_role("combobox").fill("emission")
    page.keyboard.press("Enter")
    form = page.get_by_role("form", name="New CO2 limit")
    amount = form.get_by_label("At most")
    amount.fill("70")
    page.get_by_role("tab", name="Components").click()
    page.get_by_role("tab", name="Optimization").click()
    expect(amount).to_have_value("70")

    # It is about the fuels of this network only.
    page.get_by_role("tab", name="Components").click()
    in_thread(use_tool, server, "new_network")
    page.get_by_role("tab", name="Optimization").click()
    expect(page.get_by_role("region", name="Limits")).to_be_visible()
    expect(form).to_have_count(0)

    page.keyboard.press("Control+k")
    palette(page).get_by_role("combobox").fill("emission")
    page.keyboard.press("Enter")
    expect(amount).to_have_value("")
    amount.fill("80")
    page.get_by_role("tab", name="Components").click()
    in_thread(use_tool, server, "new_network")
    page.keyboard.press("Control+k")
    palette(page).get_by_role("combobox").fill("emission")
    page.keyboard.press("Enter")
    expect(amount).to_have_value("")


def test_the_menu_to_add_fits_into_a_low_window(page: Page) -> None:
    page.set_viewport_size({"width": 1280, "height": 600})
    show_list(page, "Components")
    explorer(page).get_by_role("button", name="Add to the components").click()
    last = page.locator(".menu-list button").last
    last.scroll_into_view_if_needed()
    expect(last).to_be_in_viewport(ratio=1)
    last.click()
    expect(page.get_by_role("dialog")).to_be_visible()


def test_the_menu_to_add_stays_usable_with_many_cases(server: Any, page: Page) -> None:
    page.set_viewport_size({"width": 1280, "height": 720})
    weights = {f"scenario {i}": 0.1 for i in range(10)}
    in_thread(use_tool, server, "set_scenarios", weights=weights)
    in_thread(use_tool, server, "duplicate_network", name="Copy")
    # The lists start anew with another network, which closes the menu.
    cases = page.get_by_role("region", name="Cases")
    copy = cases.get_by_role("button", name="Copy", exact=True)
    expect(copy).to_have_attribute("aria-pressed", "true")
    show_list(page, "Components")
    button = explorer(page).get_by_role("button", name="Add to the components")
    button.scroll_into_view_if_needed()
    button.click()
    entries = page.locator(".menu-list button")

    def can_be_seen(entry: Any) -> bool:
        # The page may still move, so scroll again each time.
        entry.scroll_into_view_if_needed()
        inside = """(entry) => {
            const [one, all] = [entry, entry.closest(".menu-list")]
                .map((part) => part.getBoundingClientRect());
            // The browser scrolls by whole pixels.
            return one.top >= all.top - 1 && one.bottom <= all.bottom + 1
                && all.top >= 0 && all.bottom <= window.innerHeight;
        }"""
        return entry.evaluate(inside)

    for entry in (entries.first, entries.last):
        eventually(page, partial(can_be_seen, entry), True)
    # Something else that scrolls, such as an answer of the agent, does not close it.
    page.evaluate("document.querySelector('footer').dispatchEvent(new Event('scroll'))")
    expect(entries.first).to_be_visible()
    entries.last.click()
    expect(page.get_by_role("dialog")).to_be_visible()


def test_the_menu_to_add_follows_its_button(server: Any, page: Page) -> None:
    page.set_viewport_size({"width": 1280, "height": 720})
    show_list(page, "Components")
    button = explorer(page).get_by_role("button", name="Add to the components")
    button.click()
    menu = page.locator(".menu-list")
    before = menu.bounding_box()
    # The agent adds cases above it meanwhile.
    weights = {f"scenario {i}": 0.25 for i in range(4)}
    in_thread(use_tool, server, "set_scenarios", weights=weights)

    def distance() -> Any:
        one, other = button.bounding_box(), menu.bounding_box()
        assert before and one and other
        moved = other["y"] > before["y"] + 20
        return moved and round(other["y"] - one["y"] - one["height"])

    eventually(page, distance, 6)
    expect(menu).to_be_in_viewport(ratio=1)


def test_help_has_the_keys_that_work_now(server: Any, page: Page) -> None:
    page.keyboard.press("F1")
    window = page.get_by_role("dialog", name="Help")
    expect(window.get_by_role("row", name="Optimize")).to_contain_text("Ctrl+Shift")
    expect(window.get_by_role("link")).to_have_attribute("href", re.compile("github"))
    window.get_by_role("button", name="Close").click()
    in_thread(use_tool, server, "open_panel", panel="help")
    expect(window).to_be_visible()
    # What the agent opens then is not hidden behind it.
    in_thread(use_tool, server, "open_panel", panel="components")
    expect(window).to_be_hidden()
    expect(page.get_by_label("Component type")).to_be_visible()


def test_an_empty_network_says_what_to_do_first(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "new_network")
    steps = page.get_by_role("region", name="First steps")
    expect(steps).to_contain_text("This network is empty")
    expect(steps.get_by_role("button", name="Add a load")).to_be_disabled()
    page.get_by_role("button", name="Optimize", exact=True).click()
    problem = page.get_by_role("alert")
    expect(problem).to_contain_text("has no buses yet")
    problem.get_by_role("button", name="Close").click()

    steps.get_by_role("button", name="Add a bus").click()
    form = new(page, "Bus")
    form.get_by_label("name").fill("Here")
    page.wait_for_timeout(500)
    box = map_view(page).bounding_box()
    assert box
    # Far from the middle, where a map that fits itself to the bus would put it.
    x, y = box["x"] + box["width"] / 4, box["y"] + box["height"] / 2
    page.mouse.click(x, y)
    expect(form.get_by_label("Longitude")).not_to_have_value("0")
    form.get_by_role("button", name="Create").click()
    expect(listed(page, "Bus", "Here")).to_be_visible()

    # The next form is as wide, so the bus is where the click was.
    steps.get_by_role("button", name="Add a load").click()
    load = new(page, "Load")
    page.wait_for_timeout(800)
    load.get_by_label("bus").select_option("")
    page.mouse.click(x, y)
    expect(load.get_by_label("bus")).to_have_value("Here")
    load.get_by_role("button", name="Create").click()

    steps.get_by_role("button", name="Add a generator").click()
    generator = new(page, "Generator")
    expect(generator.get_by_label("carrier")).to_have_attribute("list", re.compile("."))
    generator.get_by_role("button", name="Create").click()
    expect(steps).to_be_hidden()


def test_the_agent_folds(server: Any, page: Page) -> None:
    def right() -> Any:
        return server.session.view.get("right")

    strip = page.get_by_role("toolbar", name="Panel on the right")
    message = page.get_by_role("textbox", name="Message")
    page.get_by_role("button", name="Fold the agent").click()
    expect(message).to_be_hidden()
    opens = strip.get_by_role("button", name="Open")
    expect(opens).to_be_focused()
    eventually(page, right, {"size": "folded"})
    page.keyboard.press("Control+Shift+b")
    expect(message).to_be_visible()
    eventually(page, right, {"size": "normal"})

    # The agent can do the same.
    in_thread(use_tool, server, "open_panel", panel="agent", size="folded")
    expect(strip).to_be_visible()
    strip.get_by_role("button", name="Agent").click()
    expect(message).to_be_focused()

    # In a narrow window, both sides fold, and what is open covers the main area.
    page.set_viewport_size({"width": 720, "height": 450})
    expect(strip).to_be_visible()
    expect(explorer(page)).to_be_hidden()
    main = page.get_by_role("main")
    box = main.bounding_box()
    assert box and box["width"] >= 400
    in_thread(use_tool, server, "open_panel", panel="agent")
    expect(message).to_be_visible()
    assert main.bounding_box() == box
    expect(page.get_by_role("button", name="Optimize", exact=True)).to_be_in_viewport(
        ratio=1
    )
    # A wide window is as it was before, whatever one did in the narrow one.
    in_thread(use_tool, server, "open_panel", panel="agent", size="folded")
    page.reload()
    expect(strip).to_be_visible()
    page.set_viewport_size({"width": 1280, "height": 720})
    expect(explorer(page)).to_be_visible()
    expect(message).to_be_visible()
    # The cursor does not get lost.
    message.focus()
    page.set_viewport_size({"width": 720, "height": 450})
    expect(opens).to_be_focused()


def test_the_cursor_comes_back(page: Page) -> None:
    show_list(page, "Components")
    menu = page.get_by_role("button", name="Add to the components")
    menu.focus()
    page.keyboard.press("Enter")
    entries = page.locator(".menu-list button")
    expect(entries.first).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(entries.nth(1)).to_be_focused()
    page.keyboard.press("Escape")
    expect(menu).to_be_focused()

    page.keyboard.press("Enter")
    page.locator(".menu-list").get_by_role("button", name="Load", exact=True).press(
        "Enter"
    )
    form = new(page, "Load")
    expect(form.locator(":focus")).to_have_count(1)
    page.keyboard.press("Escape")
    expect(form).to_have_count(0)
    expect(menu).to_be_focused()

    button = page.get_by_role("button", name="Save as")
    button.focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog", name="Save as")).to_be_visible()
    page.keyboard.press("Escape")
    expect(button).to_be_focused()


def test_the_panel_on_the_left_can_be_wider(server: Any, page: Page) -> None:
    long = "urban decentral solar thermal collector"
    both = [{"type": "Carrier", "name": f"{long} {end}"} for end in ("new", "old")]
    in_thread(use_tool, server, "create_components", components=both)
    # The whole name can be read.
    for one in both:
        name = page.locator("nav .name").get_by_text(one["name"], exact=True).first
        assert name.evaluate("e => e.scrollWidth <= e.clientWidth")
        assert name.evaluate("e => getComputedStyle(e).whiteSpace") == "normal"

    left = page.locator(".app > .left")
    width = lambda: left.bounding_box()["width"]  # noqa: E731
    before = width()
    bar = page.get_by_role("separator", name="Width of the panel on the left")
    box = bar.bounding_box()
    assert box
    page.mouse.move(box["x"] + 3, 400)
    page.mouse.down()
    page.mouse.move(box["x"] + 103, 400)
    page.mouse.up()
    assert width() == pytest.approx(before + 100, abs=2)
    bar.press("ArrowLeft")
    assert width() < before + 90
    bar.press("Enter")
    assert width() == before
    show = partial(in_thread, use_tool, server, "open_panel", panel="groups")
    show(left_width=400)
    eventually(page, width, 400)
    eventually(page, lambda: server.session.view["left"]["width"], 400)
    page.reload()
    eventually(page, width, 400)
    show(left_width="usual")
    eventually(page, width, before)
