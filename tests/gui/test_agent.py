"""The chat, and what the agent proposes and shows."""

import os
import re
from functools import partial
from typing import Any

import pytest
from fake_speech import FakeSpeech
from gui_parts import (
    BREMEN,
    MUNICH,
    add,
    draw_as,
    eventually,
    in_thread,
    listed,
    map_view,
    new,
    schematic,
    switch,
    title,
    use_tool,
)
from playwright.sync_api import Page, expect, sync_playwright

from gridduet.core import registry
from gridduet.core.panels import LEFT, PANELS

pytestmark = pytest.mark.e2e


def test_the_agent_has_the_right_side(server: Any, page: Page) -> None:
    side = page.get_by_role("region", name="Agent", exact=True)
    message = side.get_by_label("Message to the agent")
    place = message.bounding_box()
    listed(page, "Generator", "Cologne lignite").click()
    expect(title(page)).to_have_text("Cologne lignite")
    assert place and place == message.bounding_box()
    expect(side.get_by_role("tab")).to_have_count(0)

    # A form for something new is beside the network, and does not cover it.
    munich = schematic(page).get_by_text("Munich", exact=True)
    add(page, "Generator")
    form = new(page, "Generator")
    munich.click()
    expect(form.get_by_label("Bus", exact=True)).to_have_value("Munich")
    left, area = form.bounding_box(), schematic(page).bounding_box()
    assert left and area and area["x"] + area["width"] <= left["x"] + 1
    page.keyboard.press("Escape")
    expect(form).to_have_count(0)

    # In the smallest window of the desktop app, the form is below the network.
    page.set_viewport_size({"width": 900, "height": 600})
    add(page, "Line")
    form = new(page, "Line")
    below, area = form.bounding_box(), schematic(page).bounding_box()
    assert below and area
    assert area["width"] > 300 and below["y"] - area["y"] > 120
    expect(form.get_by_role("button", name="Create")).to_be_in_viewport()
    page.keyboard.press("Escape")

    # In a low window, nothing overlaps.
    page.set_viewport_size({"width": 1300, "height": 700})
    settings = page.get_by_role("button", name="Voice settings")
    settings.click()
    preview = page.get_by_label("Preview changes first").bounding_box()
    voice = page.get_by_role("region", name="Voice").bounding_box()
    assert preview and voice and preview["y"] + preview["height"] <= voice["y"]
    settings.click(timeout=5000)


def test_terminal_runs_in_the_gui(page: Page) -> None:
    page.get_by_role("tab", name="Terminal").click()
    expect(page.locator(".xterm-rows")).to_contain_text(re.compile(r"[#$]"))
    page.keyboard.type("echo $((6*7))\n")
    expect(page.locator(".xterm-rows")).to_contain_text("42")


def test_the_chat_proposes_changes_and_goes_on(server: Any, page: Page) -> None:
    server.session.preview = True
    field = page.get_by_label("Message to the agent")
    field.fill("Add wind in Bremen")
    field.press("Enter")
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text("Please apply it.")

    bar = page.get_by_role("region", name="Proposed changes")
    expect(bar).to_contain_text("+3 added")
    card = schematic(page).locator(".busbar", has_text="Bremen")
    expect(card).to_have_attribute("data-proposed", "added")
    card.click()  # It is not there yet, so it cannot be selected.
    bar.get_by_role("button", name="Details").click()
    expect(bar.get_by_role("list")).to_contain_text("Capacity 500 MW")
    expect(listed(page, "Bus", "Bremen")).to_have_count(0)
    assert server.session.selection == []

    bar.get_by_role("button", name="Apply").click()
    expect(bar).to_be_hidden()
    expect(card).not_to_have_attribute("data-proposed", "added")
    # The agent optimizes, and opens the chart for the new bus.
    answer = chat.locator("strong", has_text="Overview")
    expect(answer).to_be_visible(timeout=60_000)
    expect(page.get_by_role("tab", name="Overview")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(page.locator(".overview").get_by_text("Bremen", exact=True)).to_be_visible()

    page.reload()
    expect(chat).to_contain_text("You applied the changes. Next: optimize")
    page.get_by_role("button", name="New conversation").click()
    expect(chat).to_contain_text("Ask about the network")


def test_the_chat_clears_the_field_once_a_message_is_sent(page: Page) -> None:
    field = page.get_by_label("Message to the agent")
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text("Ask about the network")
    for message in ("First question", "Second question"):
        field.press_sequentially(message)
        field.press("Enter")
        expect(chat.locator(".answer").last).to_contain_text(message)
        expect(field).to_have_value("", timeout=2_000)
        expect(page.get_by_role("button", name="Send")).to_be_visible()

    field.press_sequentially("Do it slowly")
    page.get_by_role("button", name="Send").click()
    expect(chat).to_contain_text("One moment.")
    expect(field).to_have_value("", timeout=2_000)
    # What you write while the agent works is not sent, and stays.
    field.press_sequentially("Then this")
    field.press("Enter")
    page.get_by_role("button", name="Stop").click()
    expect(page.get_by_role("button", name="Send")).to_be_visible()
    expect(field).to_have_value("Then this")


def test_slash_commands_and_tokens(server: Any, page: Page) -> None:
    field = page.get_by_label("Message to the agent")
    chat = page.get_by_role("log", name="Conversation")
    commands = page.get_by_role("listbox", name="Commands")
    context = page.get_by_role("group", name="Context of the agent")
    expect(chat).to_contain_text("Ask about the network")
    expect(context).to_have_count(0)
    field.press_sequentially("There is much to read")
    field.press("Enter")
    expect(chat).to_contain_text("I have read it.")
    expect(context).to_have_text("170,000 of 200K tokens. Try /compact")

    # A part of the name is only completed. The first one would clear the chat.
    field.press_sequentially("/")
    expect(commands.get_by_role("option")).to_have_count(3)
    first = commands.get_by_role("option", selected=True)
    expect(first).to_contain_text("/compact")
    field.press("ArrowUp")
    expect(first).to_contain_text("/clear")
    field.fill("")
    field.press_sequentially("/")
    expect(first).to_contain_text("/compact")
    field.press("Escape")
    expect(commands).to_have_count(0)
    expect(field).to_have_value("/")
    field.press_sequentially("c")
    page.keyboard.down("Enter")
    page.keyboard.down("Enter")  # It is held down, and repeats.
    page.keyboard.up("Enter")
    expect(field).to_have_value("/compact")
    expect(chat).not_to_contain_text("summary")
    expect(commands.get_by_role("option")).to_have_attribute("aria-disabled", "false")
    field.press("Enter")
    expect(field).to_have_value("")
    expect(chat).to_contain_text("The agent goes on with a summary")
    expect(context).to_contain_text("Shortened")

    field.press_sequentially("/optimize")
    page.get_by_role("button", name="Send").click()
    eventually(page, lambda: server.session.run is not None, True)
    assert server.session.run.actor == "human"

    # What is disabled while the agent works is not so afterwards.
    field.press_sequentially("Do it slowly")
    field.press("Enter")
    expect(chat).to_contain_text("One moment.")
    field.press_sequentially("/compact")
    option = commands.get_by_role("option")
    expect(option).to_have_attribute("aria-disabled", "true")
    page.get_by_role("button", name="Stop").click()
    expect(option).to_have_attribute("aria-disabled", "false")

    # Closing the list once does not turn the command into a message.
    field.fill("/clear")
    field.press("Escape")
    field.fill("")
    field.press_sequentially("/clear")
    expect(option).to_have_count(1)
    field.fill("")

    field.press_sequentially("/cl")
    commands.get_by_text("/clear").click()
    expect(chat).to_contain_text("Ask about the network")
    expect(context).to_have_count(0)


def test_changes_and_deletions_are_marked(server: Any, page: Page) -> None:
    server.session.preview = True
    load = {"type": "Load", "name": "Berlin load"}
    line = {"type": "Line", "name": "Hamburg-Berlin"}
    in_thread(use_tool, server, "delete_components", components=[load])
    change = line | {"values": {"s_nom": 9}}
    in_thread(use_tool, server, "update_components", components=[change])
    bar = page.get_by_role("region", name="Proposed changes")
    page.get_by_role("tab", name="Analyze").click()
    bar.get_by_role("button", name="Show in the network").click()
    bar.get_by_role("button", name="Details").click()
    expect(bar.get_by_role("listitem").first).to_contain_text("Capacity 1,500 → 9")
    asset = schematic(page).get_by_role("button", name="Berlin load")
    expect(asset).to_have_attribute("data-proposed", "removed")
    # A change of the human goes on below the proposal.
    add(page, "Bus")
    form = new(page, "Bus")
    form.get_by_label("Name", exact=True).fill("Kiel")
    form.get_by_role("button", name="Create").click()
    expect(listed(page, "Bus", "Kiel")).to_be_visible()
    expect(bar).to_contain_text("~1 changed")
    bar.get_by_role("button", name="Discard").click()
    expect(bar).to_be_hidden()
    expect(asset).not_to_have_attribute("data-proposed", "removed")


def test_the_agent_opens_panels(server: Any, page: Page) -> None:
    def is_open(name: str) -> None:
        if name in {"Map", "Schematic"}:
            expect(switch(page, name)).to_have_attribute("aria-pressed", "true")
            name = "Overview"
        tab = page.get_by_role("tab", name=name, exact=True)
        expect(tab).to_have_attribute("aria-selected", "true")

    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "select", components=[MUNICH])
    titles = {name: name.capitalize() for name in PANELS}
    titles["input_statistics"] = "Statistics"
    del titles["agent"]  # It is always visible.
    del titles["help"]  # It is a window.
    del titles["proposal"]  # It has no tab, and there is none now.
    for name in LEFT:  # Tested below.
        del titles[name]
    # Not the schematic first, because it is open already.
    for name in sorted(titles, key=lambda name: name != "components"):
        in_thread(use_tool, server, "open_panel", panel=name)
        is_open(titles[name])
    shown = {"view": "components", "type": "Generator", "components": []}
    in_thread(use_tool, server, "show_overview", **shown)
    expect(page.get_by_role("row", name="Munich solar")).to_be_visible()


def test_the_agent_shows_the_table(server: Any, page: Page) -> None:
    shown = {"filter": "munich", "sort_by": "p_nom", "columns": ["p_nom_max"]}
    in_thread(
        use_tool, server, "show_table", type="Generator", descending=True, **shown
    )
    expect(page.get_by_label("Component type")).to_have_value("Generator")
    expect(page.get_by_label("Filter")).to_have_value("munich")
    header = page.get_by_role("columnheader", name="Capacity p_nom · MW", exact=True)
    expect(header).to_have_attribute("aria-sort", "descending")
    cells = page.get_by_label(re.compile("^p_nom of "))
    values = [float(cell.input_value()) for cell in cells.all()]
    assert len(values) > 1
    assert values == sorted(values, reverse=True)
    expect(page.get_by_label(re.compile("^p_nom_max of ")).first).to_be_visible()

    load = {"type": "Load", "name": "Berlin load", "attribute": "p_set"}
    in_thread(use_tool, server, "show_time_series", **load)
    dialog = page.get_by_role("dialog", name="Time series")
    expect(dialog).to_contain_text("Demand of Berlin load")


def test_the_agent_shows_the_results(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    show = partial(in_thread, use_tool, server)
    snapshot = page.get_by_label("Snapshot", exact=True)

    scope = page.locator(".overview .scope")
    show("show_overview", drawing="map", components=[MUNICH], snapshot=3)
    expect(map_view(page)).to_be_visible()
    expect(scope).to_contain_text("Munich")
    expect(snapshot).to_have_value("3")
    show("show_overview", drawing="schematic", components=[])
    show("play_results", playing=True)
    expect(schematic(page)).to_be_visible()
    expect(scope).to_contain_text("Whole network")
    expect(page.get_by_role("button", name="Pause")).to_be_visible()
    expect(snapshot).to_have_value(re.compile("[1-9]"))
    show("show_overview", components=[MUNICH], snapshot=5)
    show("play_results", playing=True)
    expect(snapshot).to_have_value(re.compile(r"^([7-9]|1\d|2\d)$"))
    show("play_results", playing=False)
    expect(page.get_by_role("button", name="Play")).to_be_visible()
    # Everything else stays, and the agent knows it.
    expect(scope).to_contain_text("Munich")
    assert int(snapshot.input_value()) >= 7
    page.wait_for_timeout(500)
    view = server.session.view
    assert view["panel"] == "overview"
    assert view["overview"]["view"] == "time"
    assert str(view["time"]["snapshot"]) == snapshot.input_value()

    where = {"type": ["Generator"]}
    show("show_statistics", metric="supply", split_by="bus", where=where)
    panel = page.get_by_role("region", name="Statistics")
    expect(panel.get_by_role("heading", name="Supply")).to_be_visible()
    expect(panel.get_by_label("Split by")).to_have_value("bus")
    expect(panel.get_by_role("button", name="Filter (1)")).to_be_visible()
    show("show_statistics", metric="price", chart="time", components=[MUNICH])
    expect(panel.get_by_label("Chart", exact=True)).to_have_value("time")
    line = page.get_by_role("group", name="What this shows")
    expect(line).to_contain_text("Munich")
    show("show_statistics", metric="total_cost", chart="map", components=[])
    expect(panel.get_by_label("Group by")).to_have_value("bus")
    expect(panel.get_by_role("button", name="Munich")).to_be_visible()
    before = spread(panel.locator(".spot"))
    show("look_at", zoom=2)
    page.wait_for_timeout(800)
    assert spread(panel.locator(".spot")) == pytest.approx(2 * before, rel=0.05)
    with page.expect_download() as download:
        in_thread(
            use_tool,
            server,
            "show_statistics",
            metric="capacity",
            chart="table",
            save_csv=True,
        )
    assert download.value.suggested_filename == "capacity.csv"
    assert "MW" in download.value.path().read_text()
    # A second request does not replace the first one.
    files: list[str] = []
    page.on("download", lambda file: files.append(file.suggested_filename))
    for metric in ("capacity", "total_cost"):
        call = {"metric": metric, "chart": "table", "save_csv": True}
        registry.call(server.session, "show_statistics", call, "agent")
    page.wait_for_timeout(1500)
    assert files == ["capacity.csv", "total_cost.csv"]


def spread(marks: Any) -> float:
    """The width of what is drawn, from the first to the last mark."""
    boxes = [mark.bounding_box() for mark in marks.all()]
    middles = [box["x"] + box["width"] / 2 for box in boxes]
    return max(middles) - min(middles)


def test_the_agent_looks_at_buses(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)

    def at(name: str) -> Any:
        page.wait_for_timeout(700)
        bars = schematic(page).locator(".busbar")
        return bars.filter(has_text=re.compile(f"^{name}$")).bounding_box()

    before = at("Munich")
    # Another view is open, which cannot follow.
    page.get_by_role("tab", name="Components").click()
    show("look_at", components=[MUNICH], drawing="schematic")
    assert at("Munich")["width"] > before["width"]
    view = schematic(page).bounding_box()
    middle = at("Munich")["x"] + at("Munich")["width"] / 2
    assert middle == pytest.approx(view["x"] + view["width"] / 2, abs=40)
    show("look_at")
    assert at("Munich")["width"] == pytest.approx(before["width"], rel=0.1)
    show("place_in_schematic", bus="Berlin", side="right of", beside="Munich")
    show("look_at")
    munich, berlin = at("Munich"), at("Berlin")
    assert berlin["x"] > munich["x"] + munich["width"]
    assert berlin["y"] == pytest.approx(munich["y"], abs=3)
    for bus, side in (("Berlin", "above"), ("Hamburg", "below")):
        move = {"bus": bus, "side": side, "beside": "Munich"}
        registry.call(server.session, "place_in_schematic", move, "agent")
    page.wait_for_timeout(300)
    show("look_at")
    assert at("Berlin")["y"] < at("Munich")["y"] < at("Hamburg")["y"]
    # However close, what it looks at is in the middle.
    show("look_at", components=[MUNICH], drawing="map", zoom=50)
    expect(map_view(page)).to_be_visible()
    page.wait_for_timeout(700)
    box = map_view(page).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    # The tooltip is there for a moment only, until this list opens.
    expect(page.get_by_role("group", name="At Munich")).to_be_visible()


def test_the_agent_leaves_what_is_typed(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("show_table", type="Generator", sort_by="build_year")
    header = page.get_by_role("columnheader", name="build_year")
    expect(header).to_have_attribute("aria-sort", "ascending")
    cell = page.get_by_label("p_nom of Hamburg wind")
    before = cell.input_value()
    cell.select_text()
    page.keyboard.type("1")
    show("set_solver_settings", options={"time_limit": 60})
    page.wait_for_timeout(500)
    expect(cell).to_be_focused()
    page.keyboard.press("Escape")
    expect(cell).to_have_value(before)

    series = {"type": "Load", "name": "Berlin load", "attribute": "p_set"}
    show("show_time_series", **series)
    values = page.get_by_label("Values")
    expect(values).not_to_be_empty()
    values.fill("5")
    show("show_time_series", **series | {"name": "Munich load"})
    page.wait_for_timeout(500)
    expect(values).to_have_value("5")
    dialog = page.get_by_role("dialog", name="Time series")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_contain_text("Demand of Munich load")


def test_the_agent_catches_up_after_a_lost_connection(server: Any, page: Page) -> None:
    sockets: list[Any] = []

    def pass_on(socket: Any) -> None:
        sockets.append(socket)
        socket.connect_to_server()

    page.route_web_socket(re.compile("/ws/events"), pass_on)
    page.reload()
    expect(map_view(page)).to_be_visible()
    sockets[-1].close()
    registry.call(server.session, "open_panel", {"panel": "schematic"}, "agent")
    expect(schematic(page).get_by_text("Berlin", exact=True)).to_be_visible()


def test_the_agent_asks_before_it_applies(server: Any, page: Page) -> None:
    server.session.preview = True
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    in_thread(use_tool, server, "open_panel", panel="proposal")
    bar = page.get_by_role("region", name="Proposed changes")
    expect(bar.get_by_role("listitem")).to_contain_text("Bremen")
    version = server.session.proposal.state_id
    in_thread(use_tool, server, "apply_proposal", version=version)
    dialog = page.get_by_role("dialog", name="Confirmation")
    expect(dialog).to_contain_text("1 added: Bus 'Bremen'")
    assert "Bremen" not in server.session.network.buses.index
    dialog.get_by_role("button", name="Confirm").click()
    expect(bar).to_be_hidden()
    assert "Bremen" in server.session.network.buses.index


def test_talk_with_the_agent(monkeypatch: Any, request: Any) -> None:
    speech = FakeSpeech()
    speech.has_models = False
    speech.texts = ["Look at a wrong bus."]
    monkeypatch.setattr("gridduet.transport.server.Speech", lambda: speech)
    server = request.getfixturevalue("server")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH"),
            # This microphone beeps once a second.
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
            ],
        )
        page = browser.new_page()
        page.goto(f"{server.url}/#token={server.access.human_token}")
        voice = page.get_by_role("region", name="Voice")
        confirm = page.get_by_role("dialog").get_by_role("button", name="Confirm")
        in_thread(use_tool, server, "set_voice", voice="M2", listening=True)
        confirm.click()
        expect(voice.get_by_role("button", name="Download")).to_be_visible()
        eventually(
            page, lambda: server.session.view["voice"].get("status"), "no_models"
        )
        in_thread(use_tool, server, "set_voice", download=True)
        confirm.click()
        chat = page.get_by_role("log", name="Conversation")
        expect(chat).to_contain_text("Look at a wrong bus.")
        eventually(page, lambda: len(speech.spoken), 1)
        assert speech.spoken[0][::2] == ("There is no such bus.", "M2")
        assert server.session.view["voice"]["listening"]
        in_thread(use_tool, server, "set_voice", listening=False)
        expect(voice.get_by_role("button", name="Talk")).to_be_visible()
        browser.close()


def test_the_chat_helps_to_sign_in(page: Page) -> None:
    page.get_by_label("Message to the agent").fill("I did not sign in")
    page.get_by_role("button", name="Send").click()
    page.get_by_role("button", name="Open the terminal").click()
    expect(page.get_by_role("tab", name="Terminal")).to_have_attribute(
        "aria-selected", "true"
    )


def test_the_agent_does_not_interrupt_typing(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Line")
    cell = page.get_by_label("s_nom of Hamburg-Berlin")
    cell.select_text()
    page.keyboard.type("123")
    in_thread(use_tool, server, "open_panel", panel="map")
    expect(cell).to_have_count(0)
    page.get_by_role("tab", name="Components").click()
    page.get_by_label("Component type").select_option("Line")
    expect(cell).to_have_value("123")


def test_marks_go_away_with_the_proposal_while_offline(server: Any, page: Page) -> None:
    server.session.preview = True
    sockets: list[Any] = []

    def pass_on(socket: Any) -> None:
        sockets.append(socket)
        socket.connect_to_server()

    page.route_web_socket(re.compile("/ws/events"), pass_on)
    page.reload()
    draw_as(page, "Schematic")
    card = schematic(page).locator(".busbar", has_text="Bremen")
    in_thread(use_tool, server, "create_components", components=[BREMEN])
    expect(card).to_be_visible()
    sockets[-1].close()
    registry.call(server.session, "discard_proposal", {}, "human")
    expect(schematic(page).get_by_text("Berlin", exact=True)).to_be_visible()
    expect(card).to_have_count(0)
    assert len(sockets) == 2


def test_the_chat_says_early_if_nobody_is_signed_in(
    server: Any, page: Page, monkeypatch: Any, tmp_path: Any
) -> None:
    status = tmp_path / "status.json"
    status.write_text('{"loggedIn": false}')
    monkeypatch.setenv("FAKE_CLAUDE_STATUS", str(status))
    # The page has asked already, and somebody has signed out since then.
    field = page.get_by_label("Message to the agent")
    field.fill("I did not sign in")
    field.press("Enter")
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text("Claude Code is not signed in")
    again = chat.get_by_role("button", name="Try again")
    again.click()
    expect(chat.get_by_role("alert")).to_have_count(2)
    expect(again).to_be_visible()

    # Before the first message, too.
    page.get_by_role("button", name="New conversation").click()
    expect(chat).to_contain_text("The agent is not signed in yet")
    status.write_text('{"loggedIn": true}')
    expect(chat).not_to_contain_text("The agent is not signed in yet", timeout=15_000)


def test_a_model_in_the_cloud_is_not_chosen_by_itself(
    server: Any, page: Page, monkeypatch: Any
) -> None:
    async def list_models(address: str) -> tuple[list[str], None]:
        return ["big:cloud"], None

    monkeypatch.setattr("gridduet.transport.local.list_models", list_models)
    page.get_by_role("button", name="Model: Claude").click()
    page.get_by_label("Answers come from").select_option("local")
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text("no local model to chat with")
    model = page.get_by_role("combobox", name="Model", exact=True)
    expect(model).to_have_value("")
    model.select_option("big:cloud")
    eventually(page, lambda: server.session.model.name, "big:cloud")


def test_choose_a_local_model(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Model: Claude").click()
    settings = page.get_by_role("region", name="Model")
    settings.get_by_label("Answers come from").select_option("local")
    address = settings.get_by_label("Server")
    address.fill("nowhere")
    address.press("Enter")
    expect(page.get_by_text("is not the address of a server")).to_be_visible()
    address.fill("http://127.0.0.1:9")
    address.press("Enter")
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text("No model server answers at http://127.0.0.1:9")
    settings.get_by_label("Start with few tools").click()
    eventually(page, lambda: server.session.model.choice.few_tools, False)
    # The agent can do the same, and the page follows.
    in_thread(use_tool, server, "set_chat_model", model="qwen", few_tools=True)
    expect(settings.get_by_label("Start with few tools")).to_be_checked()
    expect(page.get_by_role("button", name="Model: qwen")).to_be_visible()
    in_thread(use_tool, server, "set_chat_model", local=False)
    page.get_by_role("dialog").get_by_role("button", name="Confirm").click()
    expect(page.get_by_role("button", name="Model: Claude")).to_be_visible()


def test_choose_a_provider_of_pi(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Model: Claude").click()
    settings = page.get_by_role("region", name="Model")
    source = settings.get_by_label("Answers come from")
    source.select_option("pi")
    model = settings.get_by_role("combobox", name="Model", exact=True)
    model.select_option("xai/grok-9")
    expect(page.get_by_role("button", name="Model: xai/grok-9")).to_be_visible()
    page.get_by_label("Message to the agent").fill("Hello")
    page.get_by_role("button", name="Send").click()
    chat = page.get_by_role("log", name="Conversation")
    expect(chat).to_contain_text('"model": "grok-9", "provider": "xai"')
    source.select_option("local")
    settings.get_by_label("Program that runs it").select_option("claude_code")
    eventually(page, lambda: server.session.model.choice.agent, "claude_code")
    assert server.session.model.choice.local


def test_links_in_an_answer_open_views(server: Any, page: Page) -> None:
    page.get_by_role("button", name="Optimize", exact=True).click()
    expect(page.get_by_text("Solved. Objective").first).to_be_visible(timeout=60_000)
    listed(page, "Bus", "Munich").click()
    page.get_by_label("Message to the agent").fill("Show the curtailment")
    page.get_by_role("button", name="Send").click()
    chat = page.get_by_role("log", name="Conversation")
    link = chat.get_by_role("button", name="On the map")
    expect(link).to_be_visible()
    expect(title(page)).to_have_text("Munich")

    def told() -> Any:
        told = server.session.view["statistics"]
        return told["metric"], told["chart"], told["where"], told["components"]

    where = {"carrier": ["wind"]}
    link.click()
    eventually(page, told, ("curtailment", "map", where, None))
    chat.get_by_role("button", name="Over time").click()
    eventually(page, told, ("curtailment", "time", where, None))
    chat.get_by_role("button", name="Gone").click()
    expect(page.get_by_text("There is no link '#view-9'")).to_be_visible()
    # The agent opens them as well.
    in_thread(use_tool, server, "open_link", link="#view-1")
    eventually(page, told, ("curtailment", "map", where, None))
