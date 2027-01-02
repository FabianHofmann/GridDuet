"""The network as a schematic."""

import re
from functools import partial
from typing import Any

import pypsa
import pytest
from gui_parts import (
    MUNICH,
    add,
    draw_as,
    eventually,
    explorer,
    in_thread,
    large_network,
    listed,
    map_view,
    menu_of,
    new,
    schematic,
    switch,
    title,
    use_tool,
)
from playwright.sync_api import Page, expect

from gridduet.core import registry

pytestmark = pytest.mark.e2e


def test_what_is_not_selected_fades(server: Any, page: Page) -> None:
    # With enough room for the text in the cards.
    page.set_viewport_size({"width": 1700, "height": 1300})
    faded = schematic(page).locator('[data-faded="true"]')
    line = schematic(page).get_by_role("group", name="Line Berlin-Munich")
    path = line.locator(".react-flow__edge-path")
    munich = schematic(page).locator(".bus-card").filter(has_text="Munich solar")
    berlin = schematic(page).locator(".bus-card").filter(has_text="Berlin lignite")
    expect(faded).to_have_count(0)

    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(munich).to_have_attribute("data-faded", "false")
    expect(munich.locator(".busbar")).to_have_attribute("data-faded", "false")
    expect(munich.locator(".asset").first).to_have_attribute("data-faded", "true")
    expect(berlin).to_have_css("opacity", "0.22")
    expect(path).to_have_css("opacity", "0.22")
    # The selection keeps its colour.
    busbar = munich.locator(".busbar")
    expect(busbar).to_have_css("background-color", "rgb(47, 77, 110)")

    # While a line is drawn, all buses can be clicked.
    add(page, "Line")
    expect(faded).to_have_count(0)
    page.keyboard.press("Escape")

    listed(page, "Line", "Berlin-Munich").click()
    expect(path).to_have_css("opacity", "1")
    expect(munich).to_have_attribute("data-faded", "true")
    # A carrier alone is not drawn, so nothing else fades for it.
    gas = {"type": "Carrier", "name": "gas"}
    in_thread(use_tool, server, "select", components=[gas])
    expect(faded).to_have_count(0)
    expect(path).to_have_css("opacity", "1")

    # With the results, a bus stands for everything at it, as in the numbers below.
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "show_overview", drawing="schematic")
    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(page.get_by_role("slider", name="Snapshot")).to_be_visible()
    expect(berlin).to_have_css("opacity", "0.22")
    expect(path).to_have_css("opacity", "1")
    expect(munich.locator('[data-faded="true"]')).to_have_count(0)


def test_far_away_only_the_colours_fade(server: Any, page: Page) -> None:
    session = server.session
    with session.lock:
        session.add_network(large_network(), None)
    session.publish()
    draw_as(page, "Schematic")
    view = schematic(page)
    cards = view.locator(".bus-card")
    expect(cards).to_have_count(400)
    edges = view.locator(".react-flow__edge")
    # The library draws a branch only where it finds the handles of both cards.
    expect(edges).to_have_count(len(session.network.lines) + len(session.network.links))
    first = session.network.lines.iloc[0]
    bus, line = {"type": "Bus", "name": first.bus0}, first.name
    in_thread(use_tool, server, "select", components=[bus])
    expect(view.locator('.bus-card[data-faded="false"]')).to_have_count(1)
    # Thousands of elements with an opacity of their own take the browser seconds.
    pale = view.locator('.bus-card[data-faded="true"]').first
    expect(pale).to_have_css("opacity", "1")
    name = pale.locator(".far-name")
    expect(name).to_have_css("background-color", re.compile(r"/ 0\.22\)$"))
    path = view.get_by_role("group", name=f"Line {line}", exact=True)
    path = path.locator(".react-flow__edge-path")
    expect(path).to_have_css("stroke-opacity", "0.22")
    selected = {"type": "Line", "name": line}
    in_thread(use_tool, server, "select", components=[selected])
    expect(path).to_have_css("stroke-opacity", "1")


def branch_to_click(page: Page) -> tuple[str, float, float]:
    """One that is on top somewhere, with its name and where that is."""
    page.wait_for_timeout(
        500
    )  # The view moves once more, to make room for the buttons.
    name, x, y = page.evaluate(
        """() => {
          for (const branch of document.querySelectorAll(".far-branches [data-id]")) {
            const path = branch.querySelector(".react-flow__edge-path");
            const middle = path.getPointAtLength(path.getTotalLength() / 2);
            const { x, y } = middle.matrixTransform(path.getScreenCTM());
            const top = document.elementFromPoint(x, y);
            if (branch.contains(top)) return [branch.ariaLabel, x, y];
          }
          return ["", 0, 0];
        }"""
    )
    assert name, "No branch can be reached."
    return name.split(" ", 1)[1], x, y


def show_large_network(server: Any, page: Page) -> Any:
    session = server.session
    with session.lock:
        session.add_network(large_network(), None)
    session.publish()
    draw_as(page, "Schematic")
    view = schematic(page)
    expect(view.locator(".react-flow")).to_have_attribute("data-far", "true")
    count = len(session.network.lines) + len(session.network.links)
    expect(view.locator(".react-flow__edge")).to_have_count(count)
    return session


def test_a_branch_can_be_clicked_from_far_away(server: Any, page: Page) -> None:
    show_large_network(server, page)
    name, *point = branch_to_click(page)
    page.mouse.click(*point)
    expect(title(page)).to_have_text(name)
    page.mouse.click(*point, button="right")
    menu = page.get_by_role("dialog", name="Selection", exact=True)
    expect(menu).to_be_visible()


def test_a_box_can_start_on_a_branch_from_far_away(server: Any, page: Page) -> None:
    session = show_large_network(server, page)
    name, x, y = branch_to_click(page)
    page.keyboard.down("Shift")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 40, y + 40, steps=4)
    page.mouse.move(x + 120, y + 120, steps=4)
    page.mouse.up()
    page.keyboard.up("Shift")
    eventually(page, lambda: len(session.selection) > 1, True)
    page.wait_for_timeout(300)  # Nor does the click at its end change that.
    assert len(session.selection) > 1
    # Without a box, it is a click like any other.
    chosen = lambda: [ref["name"] for ref in session.selection]  # noqa: E731
    page.keyboard.down("Shift")
    page.mouse.click(x, y)
    page.keyboard.up("Shift")
    eventually(page, chosen, [name])
    pane = schematic(page).locator(".react-flow__pane").bounding_box()
    page.mouse.click(pane["x"] + 5, pane["y"] + pane["height"] / 2)
    eventually(page, chosen, [])


def test_far_branches_end_at_cards_in_a_frame(server: Any, page: Page) -> None:
    draw_as(page, "Schematic")
    show = partial(in_thread, use_tool, server)
    show("look_at", open_composites="all")
    show(
        "place_in_schematic", bus="Hamburg storage h2", side="left of", beside="Berlin"
    )
    view = schematic(page)

    def ends(zoom: float, far: str) -> list[list[float]]:
        """Where the branches begin and end, in the units of the drawing."""
        show("look_at", zoom=zoom)
        canvas = view.locator(".react-flow")
        expect(canvas).to_have_attribute("data-far", far)
        page.wait_for_timeout(500)  # The library measures the cards once more.
        return page.evaluate(
            """() => [...document.querySelectorAll(".react-flow__edge")]
              .sort((a, b) => (a.ariaLabel < b.ariaLabel ? -1 : 1))
              .flatMap((edge) => {
                const path = edge.querySelector(".react-flow__edge-path");
                return [0, path.getTotalLength()].map((at) => {
                  const { x, y } = path.getPointAtLength(at);
                  return [x, y];
                });
              })"""
        )

    far = ends(0.2, "true")
    near = ends(5, "false")
    assert len(far) == len(near) > 4
    for one, other in zip(far, near, strict=True):
        assert one == pytest.approx(other, abs=1)


def test_the_schematic_comes_back_as_it_was(server: Any, page: Page) -> None:
    show_large_network(server, page)
    viewport = schematic(page).locator(".react-flow__viewport")
    canvas = schematic(page).locator(".react-flow")
    expect(canvas).to_have_attribute("data-far", "true")
    schematic(page).get_by_role("button", name=re.compile("zoom in", re.I)).click()
    in_thread(use_tool, server, "look_at", zoom=6)
    expect(canvas).to_have_attribute("data-far", "false")
    page.wait_for_timeout(500)
    before = viewport.get_attribute("style")
    draw_as(page, "Map")
    draw_as(page, "Schematic")
    expect(viewport).to_have_attribute("style", before)
    expect(canvas).to_have_attribute("data-far", "false")
    expect(schematic(page).locator(".busbar").first).to_be_visible()


def test_a_large_network_fits_into_the_views(server: Any, page: Page) -> None:
    server.session.workspace.mkdir(exist_ok=True)
    large_network().export_to_netcdf(server.session.workspace / "large.nc")
    in_thread(use_tool, server, "load_network", path="large.nc")
    expect(page.get_by_role("banner")).to_contain_text("Grid of 400")
    # All buses are in view, so all are drawn.
    expect(schematic(page).locator(".bus-card")).to_have_count(400)

    components = explorer(page)
    expect(components.get_by_role("button", name="bus 0", exact=True)).to_be_hidden()
    components.get_by_role("searchbox").fill("bus 39")
    components.get_by_role("button", name="bus 399", exact=True).click()
    expect(title(page)).to_have_text("bus 399")
    expect(schematic(page).locator('.bus-card[data-selected="true"]')).to_have_text(
        "bus 399"
    )


def test_a_crowded_bus_groups_its_components(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "new_network")
    n = large_network()
    n.remove("Bus", n.buses.index.difference(["bus 7", "bus 9"]))
    n.remove("Line", n.lines.index)
    n.export_to_netcdf(server.session.workspace / "small.nc")
    in_thread(use_tool, server, "load_network", path="small.nc")
    schematic(page).get_by_role("button", name="10 generators").click()
    expect(title(page)).to_contain_text("8 more")
    menu_of(page).get_by_title("Generator: select only wind 3").click()
    expect(title(page)).to_have_text("wind 3")
    page.keyboard.press("Escape")

    # Both links can be reached, although they connect the same buses.
    for name in ["up", "down"]:
        branch = schematic(page).get_by_role("group", name=f"Link {name}")
        box = branch.locator(".react-flow__edge-path").bounding_box()
        middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.click(*middle)
        expect(title(page)).to_have_text(name)


def test_a_network_without_coordinates_starts_with_the_schematic(
    server: Any, page: Page
) -> None:
    show = partial(in_thread, use_tool, server)
    page.reload()
    expect(map_view(page)).to_be_visible()
    cities = server.session.document.id
    # An untouched example would make room for the new network.
    show("update_components", components=[{**MUNICH, "values": {"v_nom": 220}}])
    show("new_network")
    expect(page.get_by_role("banner")).to_contain_text("New network")
    expect(map_view(page)).to_be_visible()  # It is empty, so a click can place a bus.
    show("create_components", components=[{"type": "Bus", "name": "Nowhere"}])
    expect(schematic(page).get_by_text("Nowhere", exact=True)).to_be_visible()
    eventually(page, lambda: server.session.view.get("panel"), "schematic")
    new = server.session.document.id

    # To open its tab is no choice, so the other network still has the map.
    page.get_by_role("tab", name="Components").click()
    page.get_by_role("tab", name="Overview").click()
    expect(schematic(page)).to_be_visible()
    show("show_cases", networks=[cities])
    expect(map_view(page)).to_be_visible()
    show("show_cases", networks=[new])
    expect(schematic(page)).to_be_visible()

    # It does not change while one edits it.
    placed = {"type": "Bus", "name": "Nowhere", "values": {"x": 9, "y": 50}}
    show("update_components", components=[placed])
    page.wait_for_timeout(500)
    expect(schematic(page)).to_be_visible()

    # A map that is chosen stays, too. To go back to the usual drawing is no choice.
    draw_as(page, "Map")
    show("update_components", components=[{**placed, "values": {"x": 10}}])
    page.wait_for_timeout(500)
    expect(map_view(page)).to_be_visible()
    draw_as(page, "Schematic")

    # A choice stays in each network.
    show("show_cases", networks=[cities])
    expect(map_view(page)).to_be_visible()
    draw_as(page, "Schematic")
    show("show_cases", networks=[new])
    show("show_cases", networks=[cities])
    expect(page.get_by_role("banner")).to_contain_text("Six German cities")
    page.wait_for_timeout(500)
    expect(schematic(page)).to_be_visible()


def test_an_edit_of_a_copy_does_not_change_the_drawing(server: Any, page: Page) -> None:
    session = server.session
    do = partial(registry.call, session, actor="human")
    n = pypsa.Network(name="Nowhere")
    n.add("Bus", ["a", "b"])
    n.add("Line", "a-b", bus0="a", bus1="b", x=1)
    with session.lock:
        session.add_network(n, None)
    session.publish()
    # A page that has just been opened has no choice of a drawing yet.
    page.reload()
    drawn = lambda name: expect(switch(page, name)).to_have_attribute(  # noqa: E731
        "aria-pressed", "true"
    )
    drawn("Schematic")
    places = [
        {"type": "Bus", "name": "a", "values": {"x": 10, "y": 50}},
        {"type": "Bus", "name": "b", "values": {"x": 11, "y": 51}},
    ]
    do("update_components", {"components": places})
    drawn("Schematic")
    do("duplicate_network", {"name": "Copy"})
    drawn("Map")
    edit = {"type": "Line", "name": "a-b", "values": {"s_nom": 5}}
    do("update_components", {"components": [edit]})
    page.wait_for_timeout(500)
    drawn("Map")


def test_a_proposal_without_coordinates_is_seen(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    page.reload()
    expect(map_view(page)).to_be_visible()
    show("new_network")
    expect(page.get_by_role("banner")).to_contain_text("New network")
    server.session.preview = True
    bar = page.get_by_role("region", name="Proposed changes")
    nowhere = {"type": "Bus", "name": "Nowhere"}
    for answer, drawing in (("Discard", map_view), ("Apply", schematic)):
        show("create_components", components=[nowhere])
        expect(schematic(page).get_by_text("Nowhere", exact=True)).to_be_visible()
        bar.get_by_role("button", name=answer).click()
        expect(bar).to_be_hidden()
        if answer == "Apply":  # The list on the left has only what is real.
            expect(listed(page, "Bus", "Nowhere")).to_be_visible()
        expect(drawing(page)).to_be_visible()

    # An empty network has the map again.
    page.get_by_role("button", name="Undo").click()
    expect(map_view(page)).to_be_visible()


def test_a_line_is_drawn_between_two_buses(server: Any, page: Page) -> None:
    form = new(page, "Line")
    lines = server.session.network.lines

    # One click on each bus.
    add(page, "Line")
    schematic(page).get_by_text("Hamburg", exact=True).click()
    schematic(page).get_by_text("Munich", exact=True).click()
    expect(form.get_by_label("Name", exact=True)).to_have_value("Hamburg-Munich")
    form.get_by_label("Reactance").fill("80")
    form.get_by_role("button", name="Create").click()
    expect(title(page)).to_have_text("Hamburg-Munich")

    # Or by dragging from one to the other. The view settles before that.
    page.wait_for_timeout(1000)
    card = schematic(page).get_by_role("group").filter(has_text="Cologne load")
    card.hover()
    handle = card.locator('[data-handleid="out"]').bounding_box()
    target = schematic(page).get_by_text("Munich", exact=True).bounding_box()
    assert handle and target
    page.mouse.move(handle["x"] + 4, handle["y"] + 4)
    page.mouse.down()
    # It can end anywhere on the card, also far from the middle.
    corner = target["x"] + 6
    page.mouse.move(corner, target["y"] - 30, steps=5)
    page.mouse.move(corner, target["y"] + target["height"] / 2, steps=3)
    page.mouse.up()
    expect(form.get_by_label("bus0")).to_have_value("Cologne")
    expect(form.get_by_label("bus1")).to_have_value("Munich")
    page.keyboard.press("Escape")
    expect(form).to_have_count(0)
    assert len(server.session.network.lines) == len(lines) + 1


def test_energy_carriers_to_draw(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    bars = schematic(page).locator(".busbar")
    link = schematic(page).get_by_label("Link Hamburg storage electrolyser")
    show("look_at", open_composites="all")
    expect(link).to_have_count(1)
    everything = bars.count()
    opener = page.get_by_role("button", name="Energy carriers to draw")
    choice = page.get_by_role("group", name="Energy carriers to draw")

    def told(wanted: list[str] | None) -> None:
        eventually(page, lambda: server.session.view.get("carriers"), wanted)

    opener.click()
    choice.get_by_role("button", name="Only AC").click()
    expect(bars).to_have_count(6)
    expect(link).to_have_count(0)
    told(["AC"])
    expect(choice.get_by_role("checkbox", name="AC")).to_be_disabled()
    choice.get_by_role("checkbox", name="hydrogen").check()
    expect(bars).to_have_count(everything)
    expect(link).to_have_count(1)
    told(None)
    page.keyboard.press("Escape")

    # The agent does the same, also while another view is open.
    page.get_by_role("tab", name="Components").click()
    show("look_at", carriers=["hydrogen"])
    expect(bars).to_have_count(everything - 6)
    told(["hydrogen"])
    # The choice stays on the map, and with a selection that it leaves out.
    draw_as(page, "Map")
    expect(opener).to_contain_text("hydrogen")
    show("select", components=[MUNICH])
    page.get_by_role("button", name="Show the selection").click()
    told(None)
    show("look_at", carriers=["hydrogen"], drawing="schematic")
    told(["hydrogen"])
    # What the agent wants to show is drawn.
    show("look_at", components=[MUNICH])
    expect(bars.filter(has_text="Munich")).to_be_in_viewport()
    show("look_at", carriers=["AC"])
    expect(bars).to_have_count(6)
    show("look_at", carriers=[])
    expect(bars).to_have_count(everything)


@pytest.mark.parametrize("size", [(1500, 950), (1100, 620), (900, 950)])
def test_no_bus_is_behind_the_buttons(
    server: Any, page: Page, size: tuple[int, int]
) -> None:
    # In the smallest one, the buttons take several rows.
    page.set_viewport_size({"width": size[0], "height": size[1]})
    in_thread(use_tool, server, "optimize")
    expect(page.locator(".run")).to_contain_text("Solved", timeout=60_000)
    for tab in ("Prepare", "Analyze"):
        page.get_by_role("tab", name=tab).click()
        corner, cards = page.locator(".corner"), schematic(page).locator(".bus-card")
        expect(cards).to_have_count(6)
        page.wait_for_timeout(500)
        boxes = [card.bounding_box() for card in cards.all()]
        above = corner.bounding_box()
        assert min(box["y"] for box in boxes) > above["y"] + above["height"]
    legend = page.locator(".legend").bounding_box()
    lowest = max(box["y"] + box["height"] for box in boxes)
    # The legend is above in a wide panel, and else below.
    if legend["y"] < boxes[0]["y"]:
        assert min(box["y"] for box in boxes) > legend["y"] + legend["height"]
    else:
        assert lowest < legend["y"]


def test_what_is_new_is_drawn(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    bars = schematic(page).locator(".busbar")
    opener = page.get_by_role("button", name="Energy carriers to draw")

    def bus(name: str, carrier: str) -> dict[str, Any]:
        values = {"carrier": carrier, "x": 9, "y": 50}
        return {"type": "Bus", "name": name, "values": values}

    show("look_at", carriers=["hydrogen"])
    expect(bars).to_have_count(1)
    server.session.preview = True
    # A proposal is drawn, and stays when it is applied.
    show("create_components", components=[bus("Kiel", "AC")])
    expect(bars).to_have_count(2)
    page.get_by_role("button", name="Apply").click()
    expect(opener).to_contain_text("All energy carriers")
    expect(bars).to_have_count(7)
    # All means also what comes later.
    human = partial(registry.call, server.session, actor="human")
    human("create_components", {"components": [bus("Boiler", "heat")]})
    expect(bars).to_have_count(8)
    # Something new can be shown at once.
    human("look_at", {"carriers": ["heat"]})
    expect(bars).to_have_count(1)
    human("create_components", {"components": [bus("Ulm", "AC")]})
    human("look_at", {"components": [{"type": "Bus", "name": "Ulm"}]})
    expect(bars.filter(has_text="Ulm")).to_be_in_viewport()
    expect(opener).to_contain_text("2 of 3 carriers")


def test_keys_work_on_what_has_the_cursor(server: Any, page: Page) -> None:
    def selected() -> list[str]:
        return [ref["name"] for ref in server.session.selection]

    page.set_viewport_size({"width": 1700, "height": 1100})
    view = schematic(page)
    view.get_by_role("group", name="Bus Munich").focus()
    page.keyboard.press("Enter")
    eventually(page, selected, ["Munich"])
    # The load has the cursor, and the bus is selected.
    view.get_by_role("button", name="Berlin load").focus()
    page.keyboard.press("Delete")
    question = page.get_by_role("dialog", name="Confirmation")
    question.get_by_role("button", name="Confirm").click()
    session = server.session
    eventually(page, lambda: "Berlin load" in session.network.loads.index, False)
    assert "Munich" in session.network.buses.index

    # A click that takes something out of the selection does not make Delete take it.
    view.get_by_text("Hamburg", exact=True).click()
    munich = view.get_by_text("Munich", exact=True)
    munich.click(modifiers=["Control"])
    eventually(page, lambda: sorted(selected()), ["Hamburg", "Munich"])
    munich.click(modifiers=["Control"])
    eventually(page, selected, ["Hamburg"])
    page.keyboard.press("Delete")
    expect(question).to_contain_text("Bus 'Hamburg'")
    question.get_by_role("button", name="Deny").click()
    # Nothing behind the question can have the cursor.
    expect(question).to_be_hidden()

    view.get_by_role("group", name="Line Berlin-Munich").focus()
    page.keyboard.press(" ")
    eventually(page, selected, ["Berlin-Munich"])


@pytest.mark.parametrize("size", [(1280, 720), (1600, 1000)])
def test_a_small_network_can_be_read(page: Page, size: tuple[int, int]) -> None:
    page.set_viewport_size({"width": size[0], "height": size[1]})
    texts = schematic(page).locator(".asset .name, .far-name")
    expect(texts.first).to_be_visible()

    def pixels() -> float:
        element = texts.first.element_handle()
        return page.evaluate(
            """(text) => {
                const view = text.closest(".react-flow__viewport");
                // It is drawn again.
                if (!view) return 0;
                const zoom = new DOMMatrix(getComputedStyle(view).transform).a;
                return zoom * parseFloat(getComputedStyle(text).fontSize);
            }""",
            element,
        )

    eventually(page, lambda: pixels() >= 11, True)


def test_the_tabs_fit_into_one_row(server: Any, page: Page) -> None:
    """A second row takes room from the drawing."""
    tabs = page.locator("main > .tabs [role=tab]")

    def rows_are_one() -> None:
        for width in (1280, 1340, 1366, 1440, 1461, 1500, 1540, 1560, 1600, 1670):
            page.set_viewport_size({"width": width, "height": 720})
            tops = tabs.evaluate_all(
                "all => all.map(tab => tab.getBoundingClientRect().top)"
            )
            assert max(tops) - min(tops) < 10, width

    rows_are_one()
    page.get_by_role("button", name="Optimize", exact=True).click()
    analyze = page.get_by_role("tab", name="Analyze")
    expect(analyze.get_by_role("img", name="new")).to_be_visible(timeout=60_000)
    rows_are_one()
    server.session.preview = False
    gas = {"type": "Generator", "name": "Munich gas", "values": {"p_nom": 900}}
    in_thread(use_tool, server, "update_components", components=[gas])
    expect(analyze).to_contain_text("outdated")
    rows_are_one()
