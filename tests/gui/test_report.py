"""The report."""

from functools import partial
from typing import Any

import pytest
from gui_parts import eventually, in_thread, use_tool
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_a_report_by_hand_and_by_the_agent(
    server: Any, page: Page, tmp_path: Any
) -> None:
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    in_thread(use_tool, server, "open_panel", panel="report")
    page.get_by_role("button", name="Start with a summary").click()
    report = page.get_by_role("region", name="Report", exact=True)
    block = partial(report.get_by_role, "region")
    expect(block(name="Setup")).to_contain_text("7 buses and 8 lines")
    expect(block(name="Results at a glance")).to_contain_text("Total cost")
    expect(block(name="The highest price")).to_contain_text("sets the price")
    expect(block(name="Costs").get_by_role("button", name="wind")).to_be_visible()

    # Text, by the user and then by the agent.
    tools = page.get_by_role("toolbar", name="Report")
    tools.get_by_role("button", name="Text").click()
    report.get_by_label("Title", exact=True).fill("Answer")
    report.get_by_label("Text", exact=True).fill("The price is **41**.")
    report.get_by_role("button", name="Save", exact=True).click()
    answer = block(name="Answer")
    expect(answer.locator("strong")).to_have_text("41")
    id_ = server.session.notes["report"]["blocks"][-1]["id"]
    change = [{"id": id_, "text": "The price is **42**. ![x](https://a.b/c.png)"}]
    in_thread(use_tool, server, "edit_report", change=change)
    expect(answer.locator("strong")).to_have_text("42")
    expect(answer.locator("img")).to_have_count(0)
    answer.hover()
    answer.get_by_role("button", name="Move up").click()
    names = report.locator(".report-block")
    expect(names.nth(-2)).to_have_attribute("aria-label", "Answer")
    names.last.hover()
    names.last.get_by_role("button", name="Remove").click()
    expect(names.last).to_have_attribute("aria-label", "Answer")
    tools.get_by_role("button", name="Undo in the report").click()
    expect(names.last).to_have_attribute("aria-label", "The highest price")

    # A click on a time leads to what drives it.
    chart = block(name="Supply and demand over time").get_by_role("img")
    chart.click(position={"x": 52, "y": 60})
    expect(page.locator(".explain").last).to_contain_text("06-01 00:00")
    expect(page.get_by_role("tab", name="Overview")).to_have_attribute(
        "aria-selected", "true"
    )
    in_thread(use_tool, server, "open_panel", panel="report")

    # The file stands alone.
    with page.expect_download() as download:
        in_thread(use_tool, server, "export_report", format="html")
    file = tmp_path / "report.html"
    download.value.save_as(file)
    html = file.read_text()
    assert "http://127.0.0.1" not in html
    assert "<button" not in html
    assert "<script" not in html
    assert page.context.browser
    alone = page.context.browser.new_page()
    alone.goto(file.as_uri())
    expect(alone.get_by_role("heading", name="Answer")).to_be_visible()
    expect(alone.get_by_role("img", name="Energy balance over time")).to_be_visible()
    alone.close()

    # What the statistics show can go into it, too.
    in_thread(use_tool, server, "show_statistics", metric="price", chart="duration")
    statistics = page.get_by_role("region", name="Statistics", exact=True)
    statistics.get_by_role("button", name="Add to report").click()
    card = page.get_by_role("group", name="Added to the report")
    card.get_by_role("button", name="Open in the report").click()
    expect(block(name="Price", exact=True)).to_be_visible()


def test_what_is_typed_in_the_report_stays(
    server: Any, page: Page, tmp_path: Any
) -> None:
    # There is a report before the first run, too.
    in_thread(use_tool, server, "start_report", template="empty")
    text = {"kind": "text", "title": "Old", "text": "Old text"}
    in_thread(use_tool, server, "edit_report", add=[text])
    in_thread(use_tool, server, "open_panel", panel="report")
    report = page.get_by_role("region", name="Report", exact=True)
    old = report.get_by_role("region", name="Old")
    old.hover()
    old.get_by_role("button", name="Edit").click()
    title = report.get_by_label("Title", exact=True)
    title.fill("Mine")

    # The agent changes the same block, and the human looks elsewhere.
    id_ = server.session.notes["report"]["blocks"][0]["id"]
    change = [{"id": id_, "text": "New text"}]
    in_thread(use_tool, server, "edit_report", change=change)
    page.get_by_role("tab", name="Prepare", exact=True).click()
    page.get_by_role("tab", name="Report").click()
    expect(title).to_have_value("Mine")

    # A file has the last change, and not the form.
    add = [{"kind": "text", "title": "Last", "text": "The end"}]
    in_thread(use_tool, server, "edit_report", add=add)
    with page.expect_download() as download:
        in_thread(use_tool, server, "export_report", format="html")
    file = tmp_path / "report.html"
    download.value.save_as(file)
    html = file.read_text()
    assert "The end" in html
    assert "New text" in html
    assert "<form" not in html

    report.get_by_role("button", name="Save", exact=True).click()
    mine = report.get_by_role("region", name="Mine")
    expect(mine).to_contain_text("New text")
    expect(title).to_have_count(0)

    # What the agent removes meanwhile is saved as a new block.
    mine.hover()
    mine.get_by_role("button", name="Edit").click()
    report.get_by_label("Text", exact=True).fill("Kept")
    in_thread(use_tool, server, "edit_report", remove=[id_])
    expect(mine).to_have_count(0)
    report.get_by_role("button", name="Save", exact=True).click()
    expect(mine).to_contain_text("Kept")


def test_a_comparison_in_the_report(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    base = server.session.document
    show("start_report", template="empty")
    show("open_panel", panel="report")
    report = page.get_by_role("region", name="Report", exact=True)
    tools = page.get_by_role("toolbar", name="Report")
    button = tools.get_by_role("button", name="Comparison")
    expect(button).to_be_disabled()

    show("duplicate_network", name="More wind")
    copy = server.session.document
    wind = {"type": "Generator", "name": "Hamburg wind"}
    solar = {"type": "Generator", "name": "Munich solar"}
    show("update_components", components=[{**wind, "values": {"p_nom": 9000}}])
    show("delete_components", components=[solar])
    page.get_by_role("button", name="Confirm").click()
    show("optimize")
    show("get_state", wait=50)

    # The user chooses both cases.
    button.click()
    first = report.get_by_label("From", exact=True)
    second = report.get_by_label("To", exact=True)
    expect(first).to_have_value("0", timeout=60_000)
    expect(second).to_have_value("1")
    report.get_by_role("button", name="Save", exact=True).click()
    block = report.get_by_role("region", name=f"What changes from {base.name}")
    said = "p_nom of Hamburg wind rises from 6,000 to 9,000"
    expect(block).to_contain_text(said, timeout=60_000)
    # What this network does not have cannot be selected.
    expect(block).to_contain_text("Munich solar is gone")
    expect(block.get_by_role("button", name="Hamburg wind").first).to_be_visible()
    expect(block.get_by_role("button", name="Munich solar")).to_have_count(0)

    # It stays as it was until somebody renews it.
    show("update_components", components=[{**wind, "values": {"p_nom": 9500}}])
    show("optimize")
    show("get_state", wait=50)
    expect(block).to_contain_text("What this compares has changed since")
    expect(block).to_contain_text(said)
    block.get_by_role("button", name="Update it").click()
    expect(block).to_contain_text("from 6,000 to 9,500", timeout=60_000)
    expect(block).not_to_contain_text("has changed since")

    # Without the other network it is still there.
    show("update_components", components=[{**wind, "values": {"p_nom": 9600}}])
    show("optimize")
    show("get_state", wait=50)
    in_thread(server.session.close_network, base)
    show("select", components=[wind])
    expect(block).to_contain_text(f"Open {base.name} to update it")
    expect(block).to_contain_text("from 6,000 to 9,500")

    block.hover()
    block.get_by_role("button", name="Edit").click()
    expect(report).to_contain_text("Then you can choose other cases")
    expect(report.get_by_label("From", exact=True)).to_have_count(0)
    report.get_by_role("button", name="Cancel").click()

    # That of two scenarios follows each run. The agent adds one, too.
    show("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    less = {**wind, "values": {"p_nom": 100}}
    show("update_components", components=[less], scenario="calm")
    show("optimize")
    show("get_state", wait=50)
    show("edit_report", add=[{"kind": "comparison"}])
    live = report.get_by_role("region", name="What changes from calm to windy")
    expect(live).to_contain_text("rises from 100 to 9,600", timeout=60_000)
    live.hover()
    live.get_by_role("button", name="Edit").click()
    first = report.get_by_label("From", exact=True)
    expect(first).to_have_value("0", timeout=60_000)
    assert server.session.document is copy


def test_charts_of_runs_and_networks(server: Any, page: Page, tmp_path: Any) -> None:
    show = partial(in_thread, use_tool, server)
    names = {"type": "Generator", "attribute": "p_nom", "names": ["Hamburg wind"]}

    def sweep(*values: int) -> None:
        show("run_sensitivity", **names, change="set", values=list(values))
        show("get_state", wait=50)

    sweep(6000, 3000)
    base = server.session.document
    show("show_statistics", metric="supply", chart="runs")
    statistics = page.get_by_role("region", name="Statistics", exact=True)
    statistics.get_by_role("button", name="Add to report").click()
    card = page.get_by_role("group", name="Added to the report")
    card.get_by_role("button", name="Open in the report").click()
    report = page.get_by_role("region", name="Report", exact=True)
    over = "Supply over p_nom of Hamburg wind"
    chart = report.get_by_role("region", name=over)
    # The same points as in the statistics, but the runs may be gone.
    expect(chart.get_by_role("img", name="wind, 3,000")).to_be_visible()
    expect(chart.get_by_role("button", name="wind, 3,000")).to_have_count(0)

    # New runs do not change it until somebody asks for that.
    sweep(6000, 9000)
    expect(chart).to_contain_text("What this compares has changed since")
    expect(chart.get_by_role("img", name="wind, 3,000")).to_be_visible()
    chart.get_by_role("button", name="Update it").click()
    expect(chart.get_by_role("img", name="wind, 9,000")).to_be_visible()
    expect(chart).not_to_contain_text("has changed since")

    # The form offers the runs, too.
    tools = page.get_by_role("toolbar", name="Report")
    tools.get_by_role("button", name="Chart").click()
    report.get_by_label("Chart", exact=True).select_option("runs")
    report.get_by_label("Title", exact=True).fill("By hand")
    report.get_by_role("button", name="Save", exact=True).click()
    by_hand = report.get_by_role("region", name="By hand")
    expect(by_hand.get_by_role("img", name="wind, 9,000").first).to_be_visible()

    # Two networks side by side, over time, chosen in the form.
    show("duplicate_network", name="More wind")
    wind = {"type": "Generator", "name": "Hamburg wind", "values": {"p_nom": 12000}}
    show("update_components", components=[wind])
    show("optimize")
    show("get_state", wait=50)
    show("show_cases", networks=[server.session.document.id, base.id])
    show("open_panel", panel="report")
    tools.get_by_role("button", name="Chart").click()
    report.get_by_role("button", name=f"Compare {base.name}, More wind").click()
    report.get_by_label("Chart", exact=True).select_option("time")
    report.get_by_label("Title", exact=True).fill("Both")
    report.get_by_role("button", name="Save", exact=True).click()
    both = report.get_by_role("region", name="Both", exact=True)
    panes = both.get_by_role("img", name="over time")
    expect(panes).to_have_count(2)

    # Everything is still there without the other network and the runs.
    show("close_network", network=base.id)
    page.get_by_role("button", name="Confirm").click()
    show("select", components=[])
    both.hover()
    both.get_by_role("button", name="Edit").click()
    expect(report).to_contain_text(f"Open {base.name} to update it")
    report.get_by_role("button", name="Cancel").click()
    expect(panes).to_have_count(2)
    with page.expect_download() as download:
        show("export_report", format="html")
    file = tmp_path / "report.html"
    download.value.save_as(file)
    assert page.context.browser
    alone = page.context.browser.new_page()
    alone.goto(file.as_uri())
    points = alone.get_by_role("region", name=over).locator("circle")
    expect(points.first).to_be_visible()
    expect(alone.get_by_role("img", name="over time")).to_have_count(2)
    # This network has more wind than the one with the runs, and the file says so.
    expect(alone.get_by_text("has changed since")).to_have_count(2)
    expect(alone.get_by_text("Update it")).to_have_count(0)
    alone.close()


def test_the_keys_undo_what_is_looked_at(server: Any, page: Page) -> None:
    page.get_by_role("tab", name="Components").click()
    cell = page.get_by_label("s_nom of Berlin-Munich")
    cell.fill("950")
    cell.press("Enter")
    in_thread(use_tool, server, "open_panel", panel="report")
    page.get_by_role("button", name="Start empty").click()
    page.get_by_role("button", name="Setup").click()
    block = page.locator(".report-block")
    expect(block).to_have_count(1)
    notice = page.get_by_label("What has just happened")
    page.keyboard.press("Control+z")
    expect(block).to_have_count(0)
    expect(notice).to_contain_text("the last change of the report")
    assert server.session.network.lines.s_nom["Berlin-Munich"] == 950
    # The report cannot repeat it, and the network has nothing to do with it.
    page.keyboard.press("Control+Shift+z")
    page.get_by_role("tab", name="Prepare", exact=True).click()
    page.keyboard.press("Control+z")
    expect(notice).to_contain_text("Undone in the network")
    assert server.session.network.lines.s_nom["Berlin-Munich"] == 900


def test_from_analyze_to_the_report_and_back(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    parts = [
        {"kind": "section", "title": "Results", "id": "results"},
        {"kind": "text", "text": "The mix is in [@mix], and [@gone] is not there."},
        {"kind": "section", "title": "Outlook", "id": "outlook"},
    ]
    show("start_report", template="empty")
    show("edit_report", add=parts)
    show("show_statistics", metric="supply")
    statistics = page.get_by_role("region", name="Statistics", exact=True)
    statistics.get_by_role("button", name="Add to report").click()

    # The card gives it a title and a place, without leaving Analyze.
    card = page.get_by_role("group", name="Added to the report")
    expect(card).to_contain_text("Added to the report as Figure 1")
    tab = page.get_by_role("tab", name="Report")
    expect(tab).to_contain_text("1")
    card.get_by_label("Title").fill("Who supplies")
    card.get_by_label("Section").select_option(label="1 Results")
    expect(card.get_by_label("Section")).to_have_value("results")
    blocks = server.session.notes["report"]["blocks"]
    kinds = [block["kind"] for block in blocks]
    assert kinds == ["section", "text", "chart", "section"]
    figure = blocks[2]["id"]
    # The next one goes to the same section.
    show("show_statistics", metric="price", chart="time")
    statistics.get_by_role("button", name="Add to report").click()
    expect(card).to_contain_text("as Figure 2")
    expect(card.get_by_label("Section")).to_have_value("results")
    card.get_by_role("button", name="Take it out").click()
    expect(card).to_have_count(0)
    assert len(server.session.notes["report"]["blocks"]) == 4
    expect(tab).to_contain_text("1")

    tab.click()
    report = page.get_by_role("region", name="Report", exact=True)
    expect(report.get_by_role("heading", name="1 Results")).to_be_visible()
    block = report.get_by_role("region", name="Who supplies")
    expect(block).to_contain_text("Figure 1. Who supplies")
    change = [{"id": blocks[1]["id"], "text": f"See [@{figure}] and [@gone]."}]
    show("edit_report", change=change)
    expect(report.get_by_role("link", name="Figure 1")).to_be_visible()
    expect(report.get_by_text("[@gone]")).to_have_class("warning")

    # The outline is on the left, and goes to each part.
    outline = page.get_by_role("navigation", name="Outline of the report")
    outline.get_by_role("button", name="2 Outlook").click()
    expect(page.locator("#block-outlook")).to_have_attribute("data-found", "true")
    lists = page.get_by_role("group", name="Lists")
    lists.get_by_role("button", name="Groups").click()
    expect(outline).to_have_count(0)
    show("open_panel", panel="outline")
    expect(outline).to_be_visible()

    # Back in Analyze, it is changed there, and the title stays.
    block.hover()
    block.get_by_role("button", name="Open in Analyze").click()
    bar = page.get_by_role("group", name="From the report")
    expect(bar).to_contain_text("Figure 1 Who supplies")
    update = bar.get_by_role("button", name="Update Figure 1")
    expect(update).to_be_disabled()
    page.wait_for_timeout(600)
    statistics.get_by_label("Split by").select_option("bus")
    expect(update).to_be_enabled()
    bar.get_by_role("button", name="Add as a new one").click()
    expect(card).to_contain_text("as Figure 2")
    update.click()
    expect(update).to_be_disabled()
    saved = server.session.notes["report"]["blocks"]
    assert [(b["title"], b["split_by"]) for b in saved[2:4]] == [
        ("Who supplies", "bus"),
        ("", "bus"),
    ]
    bar.get_by_role("button", name="Report").click()
    expect(block).to_be_visible()
    expect(bar).to_have_count(0)

    # The agent does the same.
    show("show_report_block", id=figure, in_analyze=True)
    expect(bar).to_contain_text("Figure 1")
    show("show_report_block", id="outlook")
    expect(report.get_by_role("heading", name="2 Outlook")).to_be_visible()


def test_a_section_and_a_reference_by_hand(server: Any, page: Page) -> None:
    in_thread(use_tool, server, "start_report", template="empty")
    demand = {"kind": "chart", "metric": "demand", "id": "need", "title": "Demand"}
    in_thread(use_tool, server, "edit_report", add=[demand])
    in_thread(use_tool, server, "open_panel", panel="report")
    report = page.get_by_role("region", name="Report", exact=True)
    tools = page.get_by_role("toolbar", name="Report")
    save = report.get_by_role("button", name="Save", exact=True)
    tools.get_by_role("button", name="Section").click()
    expect(save).to_be_disabled()
    report.get_by_label("Title", exact=True).fill("Method")
    save.click()
    expect(report.get_by_role("heading", name="1 Method")).to_be_visible()
    tools.get_by_role("button", name="Text").click()
    text = report.get_by_label("Text", exact=True)
    text.fill("All is in ")
    report.get_by_label("Refer to").select_option(label="Figure 1: Demand")
    expect(text).to_have_value("All is in [@need]")
    save.click()
    expect(report.get_by_role("link", name="Figure 1")).to_be_visible()
    # An input opens in Prepare.
    block = report.get_by_role("region", name="Demand")
    block.hover()
    block.get_by_role("button", name="Open in Prepare").click()
    inputs = page.get_by_role("region", name="Statistics of the inputs")
    expect(inputs).to_be_visible()


def test_adding_after_the_section_is_gone(server: Any, page: Page) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("edit_report", add=[{"kind": "section", "title": "One", "id": "one"}])
    show("show_statistics", metric="supply")
    statistics = page.get_by_role("region", name="Statistics", exact=True)
    add = statistics.get_by_role("button", name="Add to report")
    card = page.get_by_role("group", name="Added to the report")
    tab = page.get_by_role("tab", name="Report")
    add.click()
    card.get_by_label("Section").select_option(label="Before the first one")
    card.get_by_label("Section").select_option(label="1 One")
    # It can be answered while the card is there.
    server.session.preview = True
    name = {"type": "Load", "name": "Berlin load"}
    show("update_components", components=[{**name, "values": {"p_set": 1}}])
    page.get_by_role("button", name="Discard").click()
    server.session.preview = False
    show("edit_report", remove=["one"])
    expect(card.get_by_label("Section")).to_have_count(0)
    add.dblclick()
    expect(card).to_contain_text("as Figure 2")
    blocks = server.session.notes["report"]["blocks"]
    assert len(blocks) == 2
    expect(tab).to_contain_text("2")
    # Nothing is lost with Escape, and what is gone does not count.
    title = card.get_by_label("Title")
    title.fill("Kept")
    title.press("Escape")
    expect(card).to_have_count(0)
    expect(tab).to_contain_text("2")
    page.wait_for_timeout(300)
    assert server.session.notes["report"]["blocks"][1]["title"] == "Kept"
    show("edit_report", remove=[blocks[0]["id"]])
    expect(tab).to_contain_text("1")

    # The agent shows another version before the view was ready.
    figure = blocks[1]["id"]
    show("show_report_block", id=figure, in_analyze=True)
    show("show_statistics", metric="supply", group_by="bus")
    bar = page.get_by_role("group", name="From the report")
    bar.get_by_role("button", name="Update Figure 1").click()
    expect(page.get_by_label("What has just happened")).to_contain_text("is updated")
    assert server.session.notes["report"]["blocks"][0]["group_by"] == "bus"
    bar.get_by_role("button", name="Close").click()
    expect(bar).to_have_count(0)


def test_a_map_goes_into_the_report(server: Any, page: Page, tmp_path: Any) -> None:
    in_thread(use_tool, server, "optimize")
    in_thread(use_tool, server, "get_state", wait=50)
    asked = {"metric": "net_balance", "chart": "map", "lines": "flow"}
    in_thread(use_tool, server, "show_statistics", **asked)
    area = page.get_by_role("region", name="Statistics", exact=True)
    expect(area.locator(".pie-map .flow").first).to_be_attached()
    expect(area.get_by_label("Lines")).to_have_value("flow")
    area.get_by_label("Lines").select_option("capacity")
    area.get_by_label("Relative to").select_option("demand")
    expect(area.locator(".map-scale")).to_contain_text("%")
    area.get_by_role("button", name="Filter").click()
    area.get_by_label("Leave out Technology").check()
    area.get_by_role("group", name="Technology").get_by_label("wind").check()
    eventually(
        page,
        lambda: server.session.view["statistics"]["where"],
        {"not carrier": ["wind"]},
    )
    page.keyboard.press("Escape")
    area.get_by_role("button", name="Add to report").click()
    expect(page.get_by_role("group", name="Added to the report")).to_be_visible()
    [block] = server.session.notes["report"]["blocks"]
    assert (block["chart"], block["lines"], block["per"]) == (
        "map",
        "capacity",
        "demand",
    )
    assert block["where"] == {"not carrier": ["wind"]}

    # The user puts it beside another one, and the file has both.
    in_thread(use_tool, server, "open_panel", panel="report")
    report = page.get_by_role("region", name="Report", exact=True)
    figure = report.locator(".report-block").first
    figure.hover()
    figure.get_by_role("button", name="Edit").click()
    report.get_by_label("Width").select_option("half")
    report.get_by_label("Lines").select_option("flow")
    report.get_by_role("button", name="Save", exact=True).click()
    cost = {"kind": "chart", "metric": "total_cost", "width": "half", "most": 1}
    in_thread(use_tool, server, "edit_report", add=[cost])
    blocks = report.locator(".report-block")
    expect(blocks).to_have_count(2)
    expect(blocks.last.locator(".bars-row")).to_have_count(2)
    first, second = (blocks.nth(i).bounding_box() for i in range(2))
    assert first and second and first["y"] == second["y"] and first["x"] < second["x"]
    with page.expect_download() as download:
        in_thread(use_tool, server, "export_report", format="html")
    file = tmp_path / "report.html"
    download.value.save_as(file)
    assert page.context.browser
    alone = page.context.browser.new_page()
    alone.goto(file.as_uri())
    picture = alone.locator(".pie-map img")
    expect(picture).to_be_visible()
    # It has a background and is not just empty.
    colour = picture.evaluate(
        """(image) => {
          const canvas = document.createElement("canvas");
          [canvas.width, canvas.height] = [1, 1];
          const drawing = canvas.getContext("2d");
          drawing.drawImage(image, 0, 0, 1, 1);
          return drawing.getImageData(0, 0, 1, 1).data[3];
        }"""
    )
    assert colour == 255
    expect(alone.locator(".pie-map .spot").first).to_be_visible()
    alone.close()


def test_money_has_its_currency_and_a_tall_key_is_below(
    server: Any, page: Page
) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("set_currency", currency="EUR")
    show("start_report", template="empty", title="CO₂ and costs")
    show("show_statistics", metric="total_cost")
    total = page.get_by_role("region", name="Statistics", exact=True)
    expect(total).to_contain_text("thousand EUR")
    # An open chart follows a change.
    show("set_currency", currency="USD")
    expect(total).to_contain_text("thousand USD")
    show("set_currency", currency="EUR")
    chart = {"kind": "chart", "metric": "total_cost", "title": "Costs", "id": "costs"}
    show("edit_report", add=[{**chart, "group_by": "type", "split_by": "name"}])
    show("open_panel", panel="report")
    report = page.get_by_role("region", name="Report", exact=True)
    costs = report.get_by_role("region", name="Costs")
    expect(costs.locator(".bars-axis > span").first).to_contain_text("EUR")
    bars, key = (
        costs.locator(each).bounding_box() for each in (".bars", ".analysis-key")
    )
    assert bars and key and key["y"] >= bars["y"] + bars["height"]
    assert key["width"] > 0.8 * bars["width"]
    with page.expect_download() as download:
        show("export_report", format="html")
    assert download.value.suggested_filename == "CO2-and-costs.html"


def test_maps_beside_each_other_have_the_same_scale_and_area(
    server: Any, page: Page
) -> None:
    show = partial(in_thread, use_tool, server)
    show("optimize")
    show("get_state", wait=50)
    show("start_report", template="empty", title="Maps")
    figure = {"kind": "chart", "metric": "supply", "chart": "map", "lines": "flow"}
    wind = figure | {"where": {"carrier": ["wind"]}, "width": "half"}
    show("edit_report", add=[figure | {"width": "half"}, wind])
    show("open_panel", panel="report")
    report = page.get_by_role("region", name="Report", exact=True)
    scales = report.locator(".map-scale")
    expect(scales).to_have_count(2)
    expect(report.locator(".pie-map .spot").first).to_be_visible()
    everything = scales.first.text_content() or ""
    expect(scales.last).to_have_text(everything)
    wind_at, all_at = (
        maps.get_by_role("button", name="Hamburg").bounding_box()
        for maps in (report.locator(".pie-map").last, report.locator(".pie-map").first)
    )
    assert wind_at and all_at
    centres = [at["y"] + at["height"] / 2 for at in (wind_at, all_at)]
    assert abs(centres[0] - centres[1]) < 1

    # Below each other, each has its own scale.
    second = server.session.notes["report"]["blocks"][1]["id"]
    show("edit_report", change=[{"id": second, "width": None}])
    expect(scales.last).not_to_have_text(everything)
