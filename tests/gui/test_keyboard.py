"""Keys and the command palette."""

import re
from typing import Any

import pypsa
import pytest
from gui_parts import (
    MUNICH,
    eventually,
    explorer,
    in_thread,
    listed,
    new,
    palette,
    schematic,
    title,
    use_tool,
)
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_keys_go_to_the_panels(server: Any, page: Page) -> None:
    keys = page.keyboard
    message = page.get_by_label("Message to the agent")
    keys.press("Control+i")
    expect(message).to_be_focused()
    message.fill("Hello")

    # From within a field, to a tab that has the cursor then.
    for key, name in [
        ("2", "Components"),
        ("3", "Composites"),
        ("4", "Optimization"),
        ("5", "Statistics"),
        ("6", "Overview"),
        ("7", "Statistics"),
        ("8", "Changes"),
        ("9", "Report"),
    ]:
        keys.press(f"Control+{key}")
        tab = page.get_by_role("tab", name=name, exact=True)
        expect(tab).to_have_attribute("aria-selected", "true")
        expect(tab).to_be_focused()
        expect(tab).to_have_attribute("title", f"{name} (Ctrl+{key})")
    expect(message).to_have_value("Hello")
    keys.press("Control+1")
    expect(schematic(page)).to_be_visible()

    # To the values of the selection, or of the first component of a type.
    in_thread(use_tool, server, "select", components=[MUNICH])
    expect(title(page)).to_have_text("Munich")
    keys.press("Control+e")
    focused = page.locator(".grid-box :focus")
    expect(focused).to_have_attribute("aria-label", re.compile("of Munich$"))
    # That is done, so the cursor does not move with the next selection.
    message.click()
    wind = {"type": "Generator", "name": "Hamburg wind"}
    in_thread(use_tool, server, "select", components=[wind])
    expect(page.get_by_label("Component type")).to_have_value("Generator")
    page.wait_for_timeout(300)
    expect(message).to_be_focused()

    keys.press("Control+j")
    log = page.get_by_role("tab", name="Log", exact=True)
    expect(log).to_have_attribute("aria-selected", "true")
    keys.press("Control+j")
    expect(log).to_have_attribute("aria-selected", "false")


def test_the_agent_opens_a_panel_without_the_cursor(server: Any, page: Page) -> None:
    page.keyboard.press("Control+2")
    page.keyboard.press("Control+i")
    message = page.get_by_label("Message to the agent")
    expect(message).to_be_focused()
    in_thread(use_tool, server, "open_panel", panel="composites")
    in_thread(use_tool, server, "open_panel", panel="components")
    tab = page.get_by_role("tab", name="Components", exact=True)
    expect(tab).to_have_attribute("aria-selected", "true")
    expect(message).to_be_focused()


def test_arrows_move_in_the_panel_on_the_left(server: Any, page: Page) -> None:
    keys = page.keyboard
    keys.press("Control+f")
    field = page.get_by_label("Find a component")
    expect(field).to_be_focused()
    keys.type("Munich")
    munich = listed(page, "Bus", "Munich")
    expect(munich).to_be_visible()
    for _ in range(30):
        keys.press("ArrowDown")
        if munich.evaluate("e => e === document.activeElement"):
            break
    expect(munich).to_be_focused()
    keys.press("Enter")
    eventually(page, lambda: server.session.selection, [MUNICH])

    # Like a click with Ctrl, and without a run.
    berlin = listed(page, "Bus", "Berlin")
    field.fill("Berlin")
    berlin.focus()
    keys.press("Control+Enter")
    both = [MUNICH, {"type": "Bus", "name": "Berlin"}]
    eventually(page, lambda: server.session.selection, both)
    assert server.session.run is None

    keys.press("Control+f")
    keys.press("Delete")
    expect(field).to_have_value("")
    assert server.session.selection == both
    fold = explorer(page).get_by_role("region", name="Line", exact=True)
    toggle = fold.locator(".toggle")
    toggle.focus()
    keys.press("ArrowRight")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    keys.press("ArrowLeft")
    expect(toggle).to_have_attribute("aria-expanded", "false")


def test_the_palette_runs_commands(server: Any, page: Page) -> None:
    keys = page.keyboard
    for key in ["k", "p", "Shift+p"]:
        keys.press(f"Control+{key}")
        expect(palette(page)).to_be_visible()
        keys.press(f"Control+{key}")
        expect(palette(page)).to_have_count(0)

    page.get_by_role("button", name="Find", exact=False).first.click()
    entries = palette(page).get_by_role("option")
    # There is nothing to undo or to cancel yet.
    expect(entries.filter(has_text="Undo")).to_have_count(0)
    expect(entries.filter(has_text="Input: Components")).to_contain_text("Ctrl+2")
    keys.type("solve")
    expect(entries.first).to_have_text("Solver")
    keys.press("Escape")
    expect(palette(page)).to_have_count(0)

    keys.press("Control+k")
    keys.type("compos")
    keys.press("Enter")
    tab = page.get_by_role("tab", name="Composites", exact=True)
    expect(tab).to_have_attribute("aria-selected", "true")
    expect(tab).to_be_focused()

    keys.press("Control+k")
    keys.type("nothing like this")
    expect(palette(page)).to_contain_text("Nothing fits")
    keys.press("Enter")
    expect(palette(page)).to_be_visible()
    keys.press("Escape")

    # Held a little longer, the keys do not close it again.
    keys.down("Control")
    keys.down("k")
    keys.down("k")
    keys.up("k")
    keys.up("Control")
    expect(palette(page)).to_be_visible()
    keys.press("Escape")

    keys.press("Control+Shift+Enter")
    expect(page.locator(".groups .new")).to_be_visible(timeout=60_000)
    assert server.session.results is not None


def test_the_palette_opens_again_at_once(page: Page) -> None:
    page.keyboard.press("Control+k")
    expect(palette(page)).to_be_visible()
    # Escape and the keys, with nothing between them, as in a page that is busy.
    page.evaluate(
        """() => {
            document.querySelector("dialog.palette").requestClose();
            const keys = { key: "k", ctrlKey: true, bubbles: true, cancelable: true };
            document.body.dispatchEvent(new KeyboardEvent("keydown", keys));
        }"""
    )
    page.wait_for_timeout(300)
    expect(palette(page)).to_be_visible()


def test_the_palette_finds_components(server: Any, page: Page) -> None:
    keys = page.keyboard
    keys.press("Control+k")
    keys.type("munich")
    expect(palette(page).get_by_role("option").first).to_contain_text("Munich")
    keys.press("Enter")
    eventually(page, lambda: server.session.selection, [MUNICH])
    keys.press("Control+k")
    keys.type("berlin load")
    keys.press("Control+Enter")
    load = {"type": "Load", "name": "Berlin load"}
    eventually(page, lambda: server.session.selection, [MUNICH, load])

    # In the table, it selects and stays there.
    keys.press("Control+2")
    keys.press("Control+k")
    keys.type("hamburg")
    keys.press("Enter")
    eventually(page, lambda: len(server.session.selection), 1)
    tab = page.get_by_role("tab", name="Components", exact=True)
    expect(tab).to_have_attribute("aria-selected", "true")


def test_saving_with_keys_takes_what_is_typed(server: Any, page: Page) -> None:
    page.keyboard.press("Control+Shift+s")
    dialog = page.get_by_role("dialog").filter(has_text="Save as")
    dialog.get_by_label("File name").fill("typed.nc")
    dialog.get_by_role("button", name="Save").click()
    eventually(page, lambda: server.session.dirty, False)

    page.keyboard.press("Control+2")
    page.get_by_label("Component type").select_option("Generator")
    cell = page.get_by_label("p_nom of Berlin lignite")
    cell.fill("12")
    state = server.session.state_id
    page.keyboard.press("Control+s")
    # The value is there before the network counts as changed.
    eventually(page, lambda: server.session.state_id != state, True)
    generators = server.session.network.generators
    assert generators.p_nom["Berlin lignite"] == 12
    # Before reading the file here, because two threads must not use NetCDF at once.
    eventually(page, lambda: server.session.dirty, False)
    saved = pypsa.Network(server.session.workspace / "typed.nc")
    assert saved.generators.p_nom["Berlin lignite"] == 12
    expect(cell).to_be_focused()


def test_keys_save_a_cell_once(server: Any, page: Page) -> None:
    page.keyboard.press("Control+2")
    page.get_by_label("Component type").select_option("Generator")
    page.get_by_label("name of Berlin lignite").fill("Berlin coal")
    page.keyboard.press("Control+k")
    expect(palette(page)).to_be_visible()
    renamed = page.get_by_label("name of Berlin coal")
    expect(renamed).to_have_count(1)
    page.wait_for_timeout(500)
    expect(page.get_by_role("alert")).to_have_count(0)


def test_a_command_to_add_goes_to_the_form(page: Page) -> None:
    page.keyboard.press("Control+2")
    page.get_by_label("Component type").select_option("Generator")
    cell = page.get_by_label("p_nom of Berlin lignite")
    value = cell.input_value()
    cell.focus()
    page.keyboard.press("Control+k")
    page.keyboard.type("add bus")
    page.keyboard.press("Enter")
    expect(new(page, "Bus").locator(":focus")).to_have_count(1)
    expect(cell).to_have_value(value)


def test_the_terminal_keeps_its_keys(page: Page) -> None:
    page.keyboard.press("Control+k")
    page.keyboard.type("terminal")
    page.keyboard.press("Enter")
    expect(page.locator(".xterm textarea")).to_be_focused()
    page.keyboard.press("Control+k")
    page.wait_for_timeout(300)
    expect(palette(page)).to_have_count(0)
    page.keyboard.press("Control+Shift+p")
    expect(palette(page)).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".xterm textarea")).to_be_focused()
