from typing import Any

import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.results import carriers


@pytest.fixture
def solved(session: Session) -> pypsa.Network:
    n = session.network
    assert n.optimize(solver_name="highs", log_to_console=False)[1] == "optimal"
    n.model.solver_model = None
    session.replace_network(n, None)
    return n


def kinds(report: Any) -> list[str]:
    return [block["kind"] for block in report["blocks"]]


def test_a_report_of_the_inputs(call: Any, session: Session) -> None:
    assert call("get_report") is None
    report = call("start_report")
    assert kinds(report) == ["setup", "chart", "chart"]
    with pytest.raises(ActionError, match="no results"):
        call("edit_report", add=[{"kind": "numbers"}])
    summary = call("get_setup_summary")
    wind = next(row for row in summary["technologies"] if row["carrier"] == "wind")
    static = session.network.generators
    own = static[static.carrier == "wind"]
    assert (wind["count"], wind["unit"]) == (len(own), "MW")
    assert wind["capacity"] == pytest.approx(own.p_nom.sum())
    assert wind["expandable"] == own.p_nom_extendable.sum()
    assert summary["demand"][0]["unit"] == "MWh"


def test_both_edit_the_same_report(call: Any, session: Session, solved: Any) -> None:
    before = session.state_id
    report = call("start_report", title="Six cities")
    assert kinds(report)[:3] == ["setup", "numbers", "chart"]
    # Power and hydrogen do not add up to anything.
    assert report["blocks"][2]["where"] == {"bus_carrier": ["AC"]}
    assert kinds(report)[-2:] == ["explanation", "explanation"]
    text = {"kind": "text", "title": "Answer", "text": "Wind is cheap."}
    report = call("edit_report", add=[text], position=0)
    assert kinds(report)[:2] == ["text", "setup"]

    first, second, *others = [block["id"] for block in report["blocks"]]
    change = [{"id": first, "text": "Wind costs 0.50."}]
    report = call("edit_report", change=change, remove=others, order=[second, first])
    assert kinds(report) == ["setup", "text"]
    assert report["blocks"][1]["title"] == "Answer"
    assert report["blocks"][1]["text"] == "Wind costs 0.50."

    # It is no input: the results stay up to date, and undo of the network is empty.
    assert session.state_id == before
    assert not session.results_outdated
    assert not session.undo_steps
    report = call("undo_report")
    assert len(report["blocks"]) == len(others) + 2


def test_blocks_are_checked(call: Any, solved: Any) -> None:
    def add(message: str, **block: Any) -> None:
        with pytest.raises(ActionError, match=message):
            call("edit_report", add=[block])

    add("needs `text`", kind="text")
    add("needs a `metric`", kind="chart")
    add("only for a chart", kind="numbers", metric="price")
    add("no values over time", kind="chart", metric="capacity", chart="time")
    add("snapshots", kind="explanation", snapshot=100_000)
    add("Nowhere", kind="numbers", components=[{"type": "Bus", "name": "Nowhere"}])
    with pytest.raises(ActionError, match="no block 'x'"):
        call("edit_report", remove=["x"])
    with pytest.raises(ActionError, match="no report"):
        call("export_report")
    assert call("get_report") is None


def run(session: Session) -> None:
    """As at the end of an optimization, but at once."""
    result = session.network.copy()
    result.optimize(solver_name="highs", log_to_console=False)
    result.model.solver_model = None
    if session.solved is None or session.results_outdated:
        session.run_key = f"run {session.state_id}"
    session.solved, session.results_state_id = result, session.state_id
    session.results_id += 1


def test_numbers_in_a_text_belong_to_a_run(call: Any, session: Session) -> None:
    blocks = [
        {"kind": "text", "text": "The demand is 40."},
        {"kind": "text", "text": "Wind is cheap."},
    ]

    def stale() -> list[bool]:
        return [block["is_stale"] for block in call("get_report")["blocks"]]

    report = call("edit_report", add=blocks)
    assert stale() == [False, False]
    run(session)
    assert stale() == [True, False]
    # Saving it as it is says that it still holds.
    text = {"id": report["blocks"][0]["id"], "text": "The demand is 40."}
    call("edit_report", change=[text])
    assert stale() == [False, False]
    call("save_network", path="a.nc")
    call("load_network", path="a.nc")
    assert stale() == [False, False]
    # The same costs do not make it the same run.
    load = {"type": "Load", "name": "Berlin load", "values": {"q_set": 1}}
    call("update_components", components=[load])
    run(session)
    assert stale() == [True, False]


def test_the_highest_price_follows_the_run(call: Any, session: Session) -> None:
    run(session)
    block = {"kind": "explanation", "snapshot": "highest_price"}
    first = call("edit_report", add=[block])["blocks"][0]["at"]
    assert session.solved is not None
    prices = session.solved.c.buses.dynamic["marginal_price"]
    prices.iloc[3] = 10_000.0
    assert first != 3
    again = call("get_report")["blocks"][0]
    assert (again["at"], again["snapshot"]) == (3, "highest_price")


def test_blocks_follow_a_new_name(call: Any, session: Session, solved: Any) -> None:
    def shown() -> Any:
        return call("get_report")["blocks"][0]["components"][0]["name"]

    bus = {"type": "Bus", "name": "Berlin"}
    call("edit_report", add=[{"kind": "numbers", "components": [bus]}])
    call("edit_report", title="New")
    call("update_components", components=[bus | {"new_name": "Bonn"}])
    assert shown() == "Bonn"
    call("undo_report")
    assert shown() == "Bonn"
    call("undo")
    assert shown() == "Berlin"
    bad = {"type": "Bus", "name": "nowhere"}
    with pytest.raises(ActionError):
        call("update_components", components=[bus | {"new_name": "Bonn"}, bad])
    assert shown() == "Berlin"
    # A change that only waits for the human changes no name yet.
    call("set_preview", on=True)
    call("update_components", actor="agent", components=[bus | {"new_name": "Bonn"}])
    assert session.proposal is not None
    assert shown() == "Berlin"


def test_a_block_of_something_deleted_can_be_edited(call: Any, solved: Any) -> None:
    load = {"type": "Load", "name": "Berlin load"}
    block = {"kind": "chart", "metric": "energy_balance", "components": [load]}
    id_ = call("edit_report", add=[block])["blocks"][0]["id"]
    call.confirm(call("delete_components", components=[load], actor="agent"))
    report = call("edit_report", change=[{"id": id_, "title": "Gone"}])
    assert report["blocks"][0]["title"] == "Gone"
    with pytest.raises(ActionError, match="Berlin load"):
        call("edit_report", change=[{"id": id_, "metric": "supply"}])


def test_the_setup_leaves_out_what_is_off(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(3))
    n.snapshot_weightings.loc[2, :] = 8.0
    n.add("Bus", "b")
    n.add("Load", "l", bus="b", p_set=1)
    n.add("Generator", "on", bus="b", carrier="coal", p_nom=100)
    n.c.generators.dynamic["marginal_cost"]["on"] = [10.0, 20.0, 60.0]
    n.add("Generator", "off", bus="b", carrier="coal", p_nom=900, active=False)
    n.add(
        "Generator",
        "new",
        bus="b",
        carrier="wind",
        p_nom_extendable=True,
        overnight_cost=1000,
        lifetime=20,
        discount_rate=0.05,
    )
    n.add("GlobalConstraint", "co2", sense="<=", constant=1234567.8)
    session.replace_network(n, None)
    summary = call("get_setup_summary")
    coal, wind = summary["technologies"]
    assert (coal["count"], coal["capacity"]) == (1, 100)
    assert coal["marginal_cost"] == pytest.approx(51)
    assert wind["marginal_cost"] is None
    assert wind["capital_cost"] == pytest.approx(80.24 * 10 / 8760, rel=0.001)
    assert summary["counts"]["Generator"] == 2
    assert "1,234,567.8" in summary["limits"][0]["text"]


def test_the_file_has_the_report(call: Any, session: Session, solved: Any) -> None:
    session.network.meta = {"author": "someone"}
    call("save_network", path="a.nc")
    assert not session.dirty
    report = call("start_report")
    assert session.dirty
    call("save_network", path="b.nc")
    assert not session.dirty
    assert "pypsa_gui" not in (session.solved.meta if session.solved else {})

    call("new_network")
    assert call("get_report") is None
    call("load_network", path="b.nc")
    again = call("get_report")
    assert again["blocks"] == report["blocks"]
    assert not again["can_undo"]
    assert not session.dirty
    call("load_network", path="a.nc")
    assert call("get_report") is None


def test_a_damaged_report_does_not_stop_the_app(call: Any, session: Session) -> None:
    session.notes = {"report": {"title": 3, "blocks": [1, {"kind": "hologram"}, {}]}}
    assert call("get_report")["blocks"] == []
    session.notes = {"report": "text"}
    assert call("get_report") is None
    blocks = [{"kind": "setup"}, {"kind": "setup", "id": "a"}]
    session.notes = {"report": {"blocks": [*blocks, blocks[1]]}}
    ids = [block["id"] for block in call("get_report")["blocks"]]
    assert len(set(ids)) == 3
    assert [b["id"] for b in call("get_report")["blocks"]] == ids
    assert len(call("edit_report", remove=ids[:1])["blocks"]) == 2


def test_a_colour_is_no_address(session: Session) -> None:
    n = session.network
    n.carriers.loc["wind", "color"] = "url(https://example.org/x.png)"
    assert carriers.color(n, "wind") == "#5b93d1"
    for own in ("#123456", "teal", "rgb(1, 2, 3)"):
        n.carriers.loc["wind", "color"] = own
        assert carriers.color(n, "wind") == own


def test_a_chart_compares_scenarios(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.add("Bus", "b")
    n.add("Load", "l", bus="b", p_set=10)
    n.add("Generator", "g", bus="b", p_nom=50, marginal_cost=5)
    n.set_scenarios({"low": 0.5, "high": 0.5})
    session.replace_network(n, None)
    run(session)
    chart = {"kind": "chart", "metric": "total_cost"}
    cases = {"scenarios": ["low", "high"], "difference": "scenario"}
    report = call("edit_report", add=[chart, chart | {"cases": cases}])
    assert report["blocks"][0]["cases"] is None
    assert report["blocks"][1]["cases"]["scenarios"] == ["low", "high"]
    with pytest.raises(ActionError, match="medium"):
        call("edit_report", add=[chart | {"cases": {"scenarios": ["medium"]}}])
    with pytest.raises(ActionError, match="only for a chart"):
        call("edit_report", add=[{"kind": "numbers", "cases": cases}])
    # What it shows is kept, whatever the statistics compare.
    call("save_network", path="a.nc")
    call("load_network", path="a.nc")
    assert call("get_report")["blocks"] == report["blocks"]


@pytest.fixture
def two(call: Any, session: Session, solved: Any) -> tuple[int, int]:
    """The example, and a copy with more wind that its results do not have yet."""
    first = session.document.id
    call("rename_network", network=first, name="Base")
    second = call("duplicate_network", name="More wind")["id"]
    wind = {"type": "Generator", "name": "Hamburg wind", "values": {"p_nom": 9000}}
    call("update_components", components=[wind])
    return first, second


def comparison(call: Any, **cases: Any) -> Any:
    block = {"kind": "comparison", **cases}
    return call("edit_report", add=[block])["blocks"][-1]


def said(block: Any) -> str:
    topics = block["kept"]["topics"]
    return " ".join(f["text"] for topic in topics for f in topic["findings"])


def test_a_comparison_of_networks_is_kept(
    call: Any, session: Session, two: tuple[int, int]
) -> None:
    first, second = two
    before, after = {"network": first}, {"network": second}
    early = comparison(call, before=before, after=after)["kept"]
    assert "Optimize again" in early["note"]
    call("optimize")
    call.wait_for_run()
    block = comparison(call, before=before, after=after)
    kept = block["kept"]
    assert kept["networks"] == ["Base", "More wind"]
    assert kept["ids"] == [first, second]
    assert "p_nom of Hamburg wind rises from 6,000 to 9,000" in said(block)
    assert not kept["is_outdated"]
    # Ids are gone with the session.
    assert block["before"]["network"] is block["after"]["network"] is None

    # The file has it, too, without the other network.
    call("save_network", path="wind.nc")
    call("load_network", path="wind.nc")
    assert call("get_report")["blocks"][-1]["kept"]["topics"] == kept["topics"]


def test_a_kept_comparison_says_when_it_is_old(
    call: Any, session: Session, two: tuple[int, int]
) -> None:
    first, second = two
    before, after = {"network": first}, {"network": second}
    id_ = comparison(call, before=before, after=after)["id"]

    def is_outdated() -> bool:
        return call("get_report")["blocks"][-1]["kept"]["is_outdated"]

    call("optimize")
    call.wait_for_run()
    assert is_outdated()
    # A note does not renew it.
    call("edit_report", change=[{"id": id_, "text": "More wind is better."}])
    assert is_outdated()
    with pytest.raises(ActionError, match="Give both"):
        call("edit_report", change=[{"id": id_, "before": before}])
    # Else it would take the network that is not open for its own.
    cases = {"before": {"scenario": None}, "after": after}
    with pytest.raises(ActionError, match="its `network`"):
        call("edit_report", change=[{"id": id_, **cases}])
    call("edit_report", change=[{"id": id_, "before": before, "after": after}])
    block = call("get_report")["blocks"][-1]
    assert not block["kept"]["is_outdated"]
    assert "The total cost falls" in said(block)
    assert block["text"] == "More wind is better."

    # The other network counts as well.
    call("show_cases", networks=[first])
    less = {"type": "Generator", "name": "Hamburg wind", "values": {"p_nom": 50}}
    call("update_components", components=[less])
    call("optimize")
    call.wait_for_run()
    call("show_cases", networks=[second])
    call("rename_network", network=first, name="Other")
    assert is_outdated()
    call.confirm(call("close_network", network=first))
    assert not is_outdated()


def test_a_comparison_within_the_network(call: Any, session: Session) -> None:
    with pytest.raises(ActionError, match="only one case"):
        comparison(call)
    names = ["calm", "windy", "a", "b"]
    call("set_scenarios", weights=dict.fromkeys(names, 0.25))
    block = comparison(call)
    assert block["kept"] is None
    calm = {"network": None, "run": None, "scenario": "calm", "period": None}
    assert block["before"] == calm
    assert block["after"]["scenario"] == "windy"
    change = {"id": block["id"], "before": block["after"], "after": block["before"]}
    block = call("edit_report", change=[change])["blocks"][-1]
    assert block["before"]["scenario"] == "windy"
    # What is not given stays.
    change = {"id": block["id"], "after": {"scenario": "a"}}
    block = call("edit_report", change=[change])["blocks"][-1]
    names = [block[side]["scenario"] for side in ("before", "after")]
    assert names == ["windy", "a"]
    with pytest.raises(ActionError, match="no case 'x"):
        comparison(call, before={"scenario": "x"})
    with pytest.raises(ActionError, match="only for a comparison"):
        call("edit_report", add=[{"kind": "setup", "before": {"scenario": "calm"}}])


def test_a_comparison_is_about_its_own_network(call: Any, two: tuple[int, int]) -> None:
    first, second = two
    call("new_network")
    with pytest.raises(ActionError, match="One of both"):
        comparison(call, before={"network": first}, after={"network": second})


def test_a_comparison_of_inputs_only_gets_old_with_an_edit(call: Any) -> None:
    first = call("new_network", template="example")["id"]
    second = call("duplicate_network")["id"]
    comparison(call, before={"network": first}, after={"network": second})
    kept = lambda: call("get_report")["blocks"][-1]["kept"]  # noqa: E731
    assert not kept()["is_outdated"]
    assert kept()["ids"] == [first, second]
    wind = {"type": "Generator", "name": "Hamburg wind", "values": {"p_nom": 100}}
    call("update_components", components=[wind])
    assert kept()["is_outdated"]
    call("undo")
    assert not kept()["is_outdated"]


@pytest.mark.parametrize("kept", [{}, [], "", 0, False, {"own": 5}])
def test_a_broken_comparison_leaves_the_others(
    call: Any, session: Session, kept: Any
) -> None:
    call("start_report", template="empty")
    call("edit_report", add=[{"kind": "text", "text": "Fine"}])
    note = session.notes["report"]
    broken = {"kind": "comparison", "id": "x", "kept": kept}
    session.note("report", {**note, "blocks": [broken, *note["blocks"]]})
    assert kinds(call("get_report")) == ["text"]


PAPER = [
    {"kind": "text", "title": "Abstract", "text": "See [@mix] and [@gone]."},
    {"kind": "section", "title": "Results", "id": "results"},
    {"kind": "chart", "metric": "supply", "id": "mix"},
    {"kind": "section", "title": "Costs", "level": 2, "id": "costs"},
    {"kind": "chart", "metric": "total_cost", "chart": "table", "id": "cost"},
    {"kind": "section", "title": "Outlook", "id": "outlook"},
]


def test_sections_figures_and_references(call: Any, solved: Any) -> None:
    def labels(report: Any) -> list[str]:
        return [block["label"] for block in report["blocks"]]

    report = call("edit_report", add=PAPER)
    numbers = ["", "Section 1", "Figure 1", "Section 1.1", "Table 1", "Section 2"]
    assert labels(report) == numbers
    assert report["blocks"][0]["broken"] == ["gone"]

    # To the end of a section, and everything after it gets another number.
    price = {"kind": "chart", "metric": "price", "id": "price"}
    report = call("edit_report", add=[price], section="results")
    assert [block["id"] for block in report["blocks"]][2:4] == ["mix", "price"]
    order = [block["id"] for block in report["blocks"]]
    order[2:4] = ["price", "mix"]
    report = call("edit_report", order=order)
    assert (
        report["blocks"][3] | {"id": "mix", "label": "Figure 2"}
        == (report["blocks"][3])
    )
    report = call("edit_report", remove=["mix"])
    assert report["blocks"][0]["broken"] == ["mix", "gone"]


def test_sections_are_checked(call: Any, solved: Any) -> None:
    call("edit_report", add=PAPER)

    def fails(message: str, **arguments: Any) -> None:
        with pytest.raises(ActionError, match=message):
            call("edit_report", **arguments)

    fails("needs a `title`", add=[{"kind": "section"}])
    fails("only a `title`", add=[{"kind": "section", "title": "A", "text": "B"}])
    fails("only for a section", add=[{"kind": "setup", "level": 1}])
    fails("already", add=[{"kind": "setup", "id": "mix"}])
    fails("not both", add=[{"kind": "setup"}], section="costs", position=0)
    fails("no section 'mix'", add=[{"kind": "setup"}], section="mix")
    fails("needs a `title`", change=[{"id": "costs", "title": " "}])


def test_a_reference_is_no_number(call: Any, session: Session, solved: Any) -> None:
    blocks = [
        {"kind": "chart", "metric": "price", "id": "fig-1"},
        {"kind": "text", "text": "See [@fig-1]."},
    ]
    call("edit_report", add=blocks)
    call("optimize")
    call.wait_for_run()
    assert not call("get_report")["blocks"][1]["is_stale"]


def test_a_figure_opens_in_analyze(call: Any, session: Session, solved: Any) -> None:
    wind = {"type": "Generator", "name": "Hamburg wind"}
    blocks = [
        {
            "kind": "chart",
            "id": "wind",
            "metric": "supply",
            "chart": "time",
            "components": [wind],
        },
        {
            "kind": "chart",
            "id": "power",
            "metric": "supply",
            "group_by": "carrier",
            "where": {"bus_carrier": ["AC"], "type": ["Generator"]},
        },
        {"kind": "numbers", "id": "numbers", "components": [wind]},
        {"kind": "explanation", "id": "why", "snapshot": 3},
        {"kind": "setup", "id": "setup"},
    ]
    call("edit_report", add=blocks)

    def opened(id_: str) -> list[Any]:
        session.view_requests.clear()
        call("show_report_block", id=id_, in_analyze=True)
        return [
            (request["action"], request["arguments"])
            for request in session.view_requests
        ]

    (first, chart), (last, figure) = opened("wind")
    assert (first, last) == ("show_statistics", "show_report_block")
    assert (chart["metric"], chart["chart"]) == ("supply", "time")
    assert (figure["id"], figure["in_analyze"]) == ("wind", True)
    assert [ref["name"] for ref in call("get_state")["selected_components"]] == [
        "Hamburg wind"
    ]
    # An energy carrier is selected there, and the other filters stay.
    (_, chart), _ = opened("power")
    assert chart["where"] == {"type": ["Generator"]}
    assert call("get_state")["selected_groups"] == [
        {"group": "bus_carrier", "label": "AC"}
    ]
    assert opened("numbers")[0][0] == "show_overview"
    (_, overview), _ = opened("why")
    assert (overview["snapshot"], overview["explained"]) == (3, True)
    with pytest.raises(ActionError, match="Only a chart"):
        opened("setup")
    with pytest.raises(ActionError, match="no block 'x'"):
        call("show_report_block", id="x")
    # Without `in_analyze`, the report opens there.
    assert call("show_report_block", id="setup")["arguments"]["id"] == "setup"
