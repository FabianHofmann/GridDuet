"""The report."""

from functools import partial
from typing import Any

import pytest
from gui_parts import in_thread, use_tool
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
    statistics.get_by_role("button", name="Added. Open the report").click()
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
    page.get_by_role("tab", name="Input", exact=True).click()
    page.get_by_role("tab", name="Output", exact=True).click()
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
    expect(block).to_contain_text("One of both networks has changed since")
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
    expect(report).to_contain_text(f"Open {base.name} to compare it again")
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
    page.get_by_role("tab", name="Input", exact=True).click()
    page.keyboard.press("Control+z")
    expect(notice).to_contain_text("Undone in the network")
    assert server.session.network.lines.s_nom["Berlin-Munich"] == 900
