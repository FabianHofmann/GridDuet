from typing import Any

import pytest

from gridduet.core.grid import ActionError
from gridduet.core.registry import ACTIONS
from gridduet.core.session import ViewRequest
from gridduet.features.links.actions import VIEWS

MUNICH = {"type": "Bus", "name": "Munich"}
BERLIN = {"type": "Bus", "name": "Berlin"}
MAP = {
    "metric": "curtailment",
    "chart": "map",
    "where": {"carrier": ["wind"]},
    "components": [],
}


def step(action: str, /, **arguments: Any) -> dict[str, Any]:
    return {"action": action, "arguments": arguments}


def shown(session: Any) -> Any:
    kept = [d.results_id for d in session.documents]
    return session.document.id, session.chosen, session.cases, kept


def test_links_only_change_the_views() -> None:
    others = {"select", "show_cases"}
    for name in VIEWS:
        act = ACTIONS[name]
        assert not act.edits_network and act.confirm is None
        is_view = act.run.__annotations__["return"] is ViewRequest
        assert is_view or name in others


def test_a_link_opens_its_view_only_after_a_click(call: Any, session: Any) -> None:
    call("optimize")
    call.wait_for_run()
    call("select", components=[MUNICH])
    before = shown(session)
    links = call(
        "create_links",
        actor="agent",
        links=[
            [step("show_statistics", **MAP)],
            [step("show_statistics", **MAP | {"chart": "time"})],
            [step("select", components=[BERLIN]), step("show_overview")],
        ],
    )
    assert [each["link"] for each in links] == ["#view-1", "#view-2", "#view-3"]
    assert "curtailment (map)" in links[0]["shows"]
    assert shown(session) == before
    assert not session.view_requests

    call("open_link", link="#view-1")
    assert session.selection == []
    request = session.view_requests[-1]
    assert request["action"] == "show_statistics"
    assert request["arguments"]["chart"] == "map"
    assert request["arguments"]["where"] == {"carrier": ["wind"]}
    # The agent can do the same.
    call("open_link", actor="agent", link="#view-3")
    assert session.selection == [BERLIN]
    assert session.view_requests[-1]["action"] == "show_overview"


def test_a_link_keeps_what_it_leaves_out(call: Any, session: Any) -> None:
    first = session.document.id
    call("select", groups=[{"group": "carrier", "label": "wind"}])
    chosen = session.chosen
    chart = step("show_statistics", metric="installed_capacity")
    [link] = call("create_links", links=[[chart]])
    call("duplicate_network", name="Another")
    other = next(d.id for d in session.documents if d.id != first)
    call("show_cases", networks=[other])
    call("select", components=[BERLIN])
    call("open_link", link=link["link"])
    assert session.document.id == first
    assert session.chosen == chosen


def test_links_are_checked(call: Any, session: Any) -> None:
    good = [step("show_table", type="Line")]
    for wrong in (
        [step("show_overview")],  # There are no results.
        [step("show_table", type="Line", colour="red")],
        [step("select", components=[{"type": "Bus", "name": "Atlantis"}])],
        [step("delete_components", components=[MUNICH])],
        [],
    ):
        with pytest.raises(ActionError):
            call("create_links", links=[good, wrong])
    assert call("create_links", links=[good])[0]["link"] == "#view-1"
    for link in ("#view-2", "#view-0", "#view-²", "https://pypsa.org"):
        with pytest.raises(ActionError, match="no link"):
            call("open_link", link=link)


def test_a_link_that_fails_changes_nothing(call: Any, session: Any) -> None:
    call("create_components", components=[{"type": "Bus", "name": "Bremen"}])
    bremen = {"type": "Bus", "name": "Bremen"}
    call("select", components=[MUNICH])
    steps = [step("select", components=[BERLIN]), step("look_at", components=[bremen])]
    call("create_links", links=[steps])
    call("undo")
    call("select", components=[MUNICH])
    before = shown(session)
    with pytest.raises(ActionError, match="Bremen"):
        call("open_link", link="#view-1")
    assert shown(session) == before
    assert not session.view_requests


def test_links_of_scenarios(call: Any, session: Any) -> None:
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    call("show_cases", scenarios=["high", "low"], difference="scenario")
    call("create_links", links=[[step("open_panel", panel="components")]])
    cases = session.cases
    call("show_cases", scenarios=["low"])
    assert session.shown_in(session.network)[0] == "low"
    call("open_link", link="#view-1")
    assert session.shown_in(session.network)[0] == "high"
    assert session.cases.scenarios == cases.scenarios
    assert session.cases.difference == "scenario"


def test_a_link_follows_a_new_name(call: Any, session: Any) -> None:
    call("select", components=[MUNICH])
    table = [step("open_panel", panel="map")]
    look = [step("look_at", components=[MUNICH])]
    call("create_links", links=[table, look])
    rename = [MUNICH | {"new_name": "Muc"}]
    session.preview = True
    call("update_components", actor="agent", components=rename)
    # It is only proposed.
    call("open_link", link="#view-1")
    assert session.selection == [MUNICH]
    call("discard_proposal")
    call("select", components=[BERLIN])
    call("update_components", components=rename)
    call("open_link", link="#view-1")
    assert session.selection == [MUNICH | {"name": "Muc"}]
    call("open_link", link="#view-2")
    call("undo")
    call("open_link", link="#view-1")
    assert session.selection == [MUNICH]


def test_a_link_keeps_the_charts_after_a_click_on_a_mark(
    call: Any, session: Any
) -> None:
    call("optimize")
    call.wait_for_run()
    call("select", components=[BERLIN], keep_charts=True)
    call("create_links", links=[[step("show_statistics", metric="supply")]])
    call("select", components=[MUNICH])
    call("open_link", link="#view-1")
    assert session.view_requests[-1]["arguments"]["components"] == []
    assert session.selection == [BERLIN]


def test_a_link_needs_only_what_it_shows(call: Any, session: Any) -> None:
    first = session.document.id
    bremen = {"type": "Bus", "name": "Bremen"}
    call("duplicate_network", name="Another")
    other = next(d.id for d in session.documents if d.id != first)
    call("show_cases", networks=[first, other])
    call("create_components", components=[bremen])
    call("select", components=[bremen])
    lines, chart = step("show_table", type="Line"), {"metric": "demand"}
    call(
        "create_links",
        links=[
            [lines],
            [step("show_statistics", **chart)],
            [step("show_statistics", **chart, components=[])],
        ],
    )
    call("undo")
    call("open_link", link="#view-1")
    assert session.view_requests[-1]["action"] == "show_table"
    call("open_link", link="#view-3")
    with pytest.raises(ActionError, match="not in the network any more"):
        call("open_link", link="#view-2")
    session.close_network(session.require_network(other))
    call("open_link", link="#view-1")
    with pytest.raises(ActionError, match="not there any more"):
        call("open_link", link="#view-3")


def test_a_link_keeps_the_scenario_beside_the_expected_value(
    call: Any, session: Any
) -> None:
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    call("show_cases", scenarios=["high"])
    call("show_cases", scenarios=[], expected=True)
    call("create_links", links=[[step("open_panel", panel="map")]])
    call("show_cases", scenarios=["low"])
    call("open_link", link="#view-1")
    assert session.shown_in(session.network)[0] == "high"
    assert session.cases.expected


def test_a_link_to_another_network_is_about_that_one(call: Any, session: Any) -> None:
    first = session.document.id
    call("duplicate_network", name="Another")
    other = next(d.id for d in session.documents if d.id != first)
    call("show_cases", networks=[other])
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    call("show_cases", scenarios=["high"])
    call("show_cases", networks=[first])
    go = step("show_cases", networks=[other])
    look = step("look_at", components=[MUNICH])
    table = step("show_table", type="Line")
    call("create_links", links=[[go, look], [go, table]])
    assert session.document.id == first
    rename = [MUNICH | {"new_name": "Muc"}]
    call("update_components", components=rename)
    call("open_link", link="#view-1")
    assert session.document.id == other
    assert session.shown_in(session.network)[0] == "high"
    call("update_components", components=rename)
    session.close_network(session.require_network(first))
    call("open_link", link="#view-1")
    with pytest.raises(ActionError, match="before the other steps"):
        call("create_links", links=[[table, go]])
    # Without the scenario, the table would show other values.
    for _ in range(2):
        call("undo")
    with pytest.raises(ActionError, match="A scenario that it shows"):
        call("open_link", link="#view-2")
    call("open_link", link="#view-1")


def test_a_link_follows_the_new_name_of_a_carrier(call: Any, session: Any) -> None:
    call("optimize")
    call.wait_for_run()
    wind = step("select", groups=[{"group": "carrier", "label": "wind"}])
    installed = MAP | {"metric": "installed_capacity"}
    call(
        "create_links",
        links=[
            [step("show_statistics", **installed)],
            [wind],
            [step("look_at", carriers=["AC"])],
            [
                step(
                    "show_statistics",
                    **installed | {"where": {"not carrier": ["wind"]}},
                )
            ],
        ],
    )
    for old, new in (("wind", "onwind"), ("AC", "power")):
        renamed = {"type": "Carrier", "name": old, "new_name": new}
        call("update_components", components=[renamed])
    call("open_link", link="#view-1")
    where = session.view_requests[-1]["arguments"]["where"]
    assert where == {"carrier": ["onwind"]}
    call("open_link", link="#view-2")
    assert session.selection == [{"type": "Generator", "name": "Hamburg wind"}]
    call("open_link", link="#view-3")
    assert session.view_requests[-1]["arguments"]["carriers"] == ["power"]
    call("open_link", link="#view-4")
    where = session.view_requests[-1]["arguments"]["where"]
    assert where == {"not carrier": ["onwind"]}


def test_a_link_keeps_a_scenario_that_only_the_results_have(
    call: Any, session: Any
) -> None:
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    call("optimize")
    call.wait_for_run()
    call("undo")
    call("set_scenarios", weights={"low": 0.5, "mid": 0.5})
    call("show_cases", scenarios=["high"])
    demand = step("show_statistics", metric="demand", chart="map")
    call("create_links", links=[[step("show_overview")], [demand]])
    call("show_cases", scenarios=["low"])
    call("open_link", link="#view-1")
    assert session.shown_in(session.solved)[0] == "high"
    call("optimize")
    call.wait_for_run()
    with pytest.raises(ActionError, match="A scenario that it shows"):
        call("open_link", link="#view-1")
    call("open_link", link="#view-2")


def test_only_links_to_results_need_the_run(call: Any, session: Any) -> None:
    sweep: dict[str, Any] = {
        "type": "Generator",
        "attribute": "marginal_cost",
        "names": ["Cologne lignite"],
        "change": "multiply",
    }
    call("run_sensitivity", **sweep, values=[1, 2])
    call.wait_for_run()
    names = list(session.document.runs)
    call("show_cases", runs=[names[-1]])
    links = [
        [step("show_statistics", metric="demand")],
        [step("open_panel", panel="map")],
        [step("show_overview")],
        [step("show_shapes", colors="price")],
    ]
    call("create_links", links=links)
    call("run_sensitivity", **sweep, values=[1, 3])
    call.wait_for_run()
    call("open_link", link="#view-1")
    call("open_link", link="#view-2")
    for link in ("#view-3", "#view-4"):
        with pytest.raises(ActionError, match="A run that it shows"):
            call("open_link", link=link)


def test_a_link_to_a_figure_of_the_report(call: Any, session: Any) -> None:
    figure = {"kind": "chart", "metric": "demand", "id": "need", "components": [BERLIN]}
    call("edit_report", add=[figure])
    before = shown(session)
    there = step("show_report_block", id="need")
    live = step("show_report_block", id="need", in_analyze=True)
    links = call("create_links", links=[[there], [live]])
    assert shown(session) == before
    assert not session.view_requests
    call("open_link", link=links[0]["link"])
    assert session.view_requests[-1]["arguments"]["in_analyze"] is False
    call("open_link", link=links[1]["link"])
    assert session.selection == [BERLIN]
    with pytest.raises(ActionError, match="no block"):
        call("create_links", links=[[step("show_report_block", id="gone")]])
