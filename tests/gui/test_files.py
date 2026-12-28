"""Files, presets and shapes to import."""

import json
import threading
from pathlib import Path
from typing import Any

import pytest
from gui_parts import (
    draw_as,
    eventually,
    in_thread,
    listed,
    map_view,
    palette,
    title,
    use_tool,
)
from playwright.sync_api import Page, expect

from gridduet.core import parts

pytestmark = pytest.mark.e2e


def test_import_shapes(server: Any, page: Page, tmp_path: Path) -> None:
    def half(name: str, south: float, north: float) -> dict[str, Any]:
        ring = [[5, south], [16, south], [16, north], [5, north], [5, south]]
        return {
            "type": "Feature",
            "properties": {"code": name[0], "name": name},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        }

    halves = [half("South", 47, 51.5), half("North", 51.5, 56)]
    file = tmp_path / "Two halves.geojson"
    file.write_text(json.dumps({"type": "FeatureCollection", "features": halves}))
    network = server.session.network
    draw_as(page, "Map")
    button = page.get_by_role("button", name="Shapes on the map")
    button.click()
    menu = page.get_by_role("group", name="Shapes on the map")
    # A new layer is drawn, also if others are hidden.
    menu.get_by_role("checkbox", name="zone").uncheck()
    with page.expect_file_chooser() as chooser:
        menu.get_by_role("button", name="Import").click()
    chooser.value.set_files(file)
    dialog = page.get_by_role("dialog", name="Import shapes")
    expect(dialog.get_by_label("Layer")).to_have_value("Two halves")
    stands_for = dialog.get_by_label("Each stands for")
    expect(stands_for.locator("option:checked")).to_have_text(
        f"The buses inside it ({len(network.buses)} of {len(network.buses)} buses)"
    )
    expect(dialog.get_by_label("Column of the buses")).to_have_value("two_halves")
    # The dialog says what is wrong, and stays.
    dialog.get_by_label("Column of the buses").fill("carrier")
    dialog.get_by_role("button", name="Import").click()
    expect(dialog.get_by_role("alert")).to_be_visible()
    dialog.get_by_label("Column of the buses").fill("half")
    dialog.get_by_role("button", name="Import").click()
    expect(dialog).to_be_hidden()
    assert server.session.network.buses.half["Munich"] == "South"
    drawn = {"layers": ["Two halves"], "colors": "layer"}
    eventually(page, lambda: server.session.view.get("shapes"), drawn)

    button.click()
    menu.get_by_role("button", name="Delete the layer Two halves").click()
    page.get_by_role("button", name="Confirm").click()
    eventually(page, lambda: len(server.session.network.shapes), 6)

    # What fits this network does not fit another one, which the agent shows meanwhile.
    button.click()
    with page.expect_file_chooser() as chooser:
        menu.get_by_role("button", name="Import").click()
    chooser.value.set_files(file)
    expect(dialog).to_be_visible()
    in_thread(use_tool, server, "new_network")
    expect(dialog).to_be_hidden()

    # Without any shapes, the button is still there. The palette has the import, too.
    button.click()
    expect(menu.get_by_text("GeoJSON")).to_be_visible()
    page.keyboard.press("Escape")
    # Early, because a key is faster than Playwright starts to watch for the dialog.
    choosers: list[Any] = []
    page.on("filechooser", choosers.append)
    page.keyboard.press("Control+k")
    expect(palette(page)).to_be_visible()
    page.keyboard.type("import shapes")
    expect(palette(page).get_by_role("option").first).to_contain_text("Import shapes")
    page.keyboard.press("Enter")
    eventually(page, lambda: len(choosers), 1)


def test_import_the_route_of_a_line(server: Any, page: Page, tmp_path: Path) -> None:
    # It passes 0.1 degrees east of Berlin.
    way = [[13.4, 52.52], [13.4, 52.6], [13.5, 52.6], [13.5, 52], [11.58, 48.14]]
    route = {
        "type": "Feature",
        "properties": {"line": "Berlin-Munich"},
        "geometry": {"type": "LineString", "coordinates": way},
    }
    file = tmp_path / "routes.geojson"
    file.write_text(json.dumps({"type": "FeatureCollection", "features": [route]}))
    draw_as(page, "Map")
    button = page.get_by_role("button", name="Shapes on the map")
    button.click()
    menu = page.get_by_role("group", name="Shapes on the map")
    menu.get_by_role("checkbox", name="zone").uncheck()
    with page.expect_file_chooser() as chooser:
        menu.get_by_role("button", name="Import").click()
    chooser.value.set_files(file)
    dialog = page.get_by_role("dialog", name="Import shapes")
    expect(
        dialog.get_by_label("Each stands for").locator("option:checked")
    ).to_have_text("The line of this name (1 of 1 found)")
    dialog.get_by_role("button", name="Import").click()
    expect(dialog).to_be_hidden()

    # At zoom 9, a degree has 728 pixels.
    berlin = [{"type": "Bus", "name": "Berlin"}]
    in_thread(use_tool, server, "look_at", components=berlin)
    page.wait_for_timeout(1000)
    box = map_view(page).bounding_box()
    assert box
    beside = box["x"] + box["width"] / 2 + 73, box["y"] + box["height"] / 2
    page.mouse.click(*beside)
    line = [{"type": "Line", "name": "Berlin-Munich"}]
    eventually(page, lambda: server.session.selection, line)
    # Without the layer, the line is straight, and nothing is there.
    page.mouse.click(beside[0], beside[1] - 150)
    eventually(page, lambda: server.session.selection, [])
    in_thread(use_tool, server, "show_shapes", layers=[])
    expect(button).to_have_text("No shapes")
    page.wait_for_timeout(500)
    page.mouse.click(*beside)
    page.wait_for_timeout(500)
    assert server.session.selection == []


def test_create_areas_around_the_buses(server: Any, page: Page) -> None:
    network = server.session.network
    north = ["Hamburg", "Berlin", "Hannover"]
    network.buses["country"] = ["N" if b in north else "" for b in network.buses.index]
    draw_as(page, "Map")
    button = page.get_by_role("button", name="Shapes on the map")
    button.click()
    menu = page.get_by_role("group", name="Shapes on the map")
    menu.get_by_role("checkbox", name="zone").uncheck()
    menu.get_by_role("button", name="Around the buses").click()
    dialog = page.get_by_role("dialog", name="Create areas")
    expect(dialog.get_by_label("Layer")).to_have_value("bus areas")
    dialog.get_by_label("Border").select_option("zone")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog).to_be_hidden()
    created = network.shapes[network.shapes["type"] == "bus areas"]
    assert set(created.idx) == {*network.buses.index[network.buses.carrier == "AC"]}
    # A new layer is drawn, also if others are hidden.
    drawn = {"layers": ["bus areas"], "colors": "layer"}
    eventually(page, lambda: server.session.view.get("shapes"), drawn)

    page.keyboard.press("Control+k")
    page.keyboard.type("areas around")
    page.keyboard.press("Enter")
    # The buses inside composites get no area.
    expect(dialog.get_by_label("Energy carrier")).to_be_hidden()
    dialog.get_by_label("One area for").select_option("country")
    expect(dialog.get_by_label("Layer")).to_have_value("country areas")
    # The dialog says what is wrong, and stays.
    dialog.get_by_label("Layer").fill(" ")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog.get_by_role("alert")).to_be_visible()
    dialog.get_by_label("Layer").fill("land")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog).to_be_hidden()
    created = server.session.network.shapes
    assert list(created[created["type"] == "land"].idx) == ["N"]

    # Who has no area is told.
    page.keyboard.press("Control+k")
    page.keyboard.type("areas around")
    page.keyboard.press("Enter")
    dialog.get_by_label("Border").select_option("land")
    dialog.get_by_role("button", name="Create").click()
    expect(dialog).to_contain_text("Without an area: Cologne, Frankfurt, Munich.")
    expect(dialog.get_by_role("button", name="Close")).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()


def test_open_a_preset(page: Page, server: Any, site: Any) -> None:
    site.go_on.clear()
    page.keyboard.press("Control+k")
    page.keyboard.type("Open a preset")
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog").filter(has_text="Or start with a preset")
    dialog.get_by_role("button", name="Open Constant power from wind and sun").click()
    cancel = dialog.get_by_role("button", name="Cancel the download of Constant power")
    cancel.click()
    site.go_on.set()
    expect(cancel).to_have_count(0)
    expect(dialog.get_by_role("alert")).to_have_count(0)

    # It goes on while the dialog is closed, and then shows the network.
    site.go_on.clear()
    dialog.get_by_role("button", name="Open Constant power from wind and sun").click()
    expect(cancel).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    expect(page.locator("header > .incoming")).to_be_visible()
    # Another dialog stays open.
    page.get_by_role("button", name="Save as").click()
    save = page.get_by_role("dialog").filter(has_text="File name")
    site.go_on.set()
    expect(page.locator("header > strong")).to_have_text(
        "Constant power from wind and sun"
    )
    expect(save).to_be_visible()
    save.get_by_role("button", name="Cancel").click()
    expect(page.locator("header > strong")).to_have_text(
        "Constant power from wind and sun"
    )

    page.get_by_role("button", name="New", exact=True).click()
    dialog.get_by_role("button", name="Open Constant power from wind and sun").click()
    expect(dialog).to_be_hidden()
    page.get_by_role("button", name="New", exact=True).click()
    dialog.get_by_role("button", name="Delete the download of Constant power").click()
    expect(dialog.get_by_text("downloaded")).to_have_count(0)
    dialog.get_by_role("button", name="Open Six German cities").click()
    expect(page.locator("header > strong")).to_have_text("Six German cities")


def test_go_on_working_while_a_file_is_written(
    server: Any, page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    write, opened = parts.save, threading.Event()

    def slow(*args: Any, **kwargs: Any) -> None:
        assert opened.wait(60)
        write(*args, **kwargs)

    monkeypatch.setattr(parts, "save", slow)
    page.get_by_role("button", name="Save as").click()
    page.get_by_role("dialog").get_by_label("File name").fill("slow")
    page.get_by_role("dialog").get_by_role("button", name="Save", exact=True).click()
    banner = page.get_by_role("banner")
    expect(banner.get_by_role("button", name="Saving …")).to_be_visible()
    listed(page, "Bus", "Munich").click()
    expect(title(page)).to_have_text("Munich")
    opened.set()
    expect(banner.get_by_role("button", name="Save", exact=True)).to_be_visible()
    expect(banner).to_contain_text("slow.nc")
    expect(banner).not_to_contain_text("unsaved")

    def full(*_: Any, **__: Any) -> None:
        raise OSError("No space left")

    monkeypatch.setattr(parts, "save", full)
    page.keyboard.press("Control+s")
    expect(page.get_by_role("alert")).to_contain_text("No space left")
