"""Charts and comparisons in a report that keep the numbers of networks and runs."""

from typing import Any

import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session

LIMIT = {"type": "GlobalConstraint", "attribute": "constant", "change": "set"}
SUPPLY = {"kind": "chart", "metric": "supply"}
RUNS = {**SUPPLY, "chart": "runs"}
DEMAND = {"type": "Load", "name": "l"}


@pytest.fixture
def small(call: Any) -> Any:
    """15 MWh from coal for 20 with 1 t each, or from gas for 50 without any."""
    call("new_network", hours=3)
    limit = {"carrier_attribute": "co2_emissions", "sense": "<=", "constant": 15}
    coal = {"bus": "b", "carrier": "coal", "p_nom": 10, "marginal_cost": 20}
    gas = {"bus": "b", "carrier": "gas", "p_nom": 10, "marginal_cost": 50}
    call(
        "create_components",
        components=[
            {"type": "Carrier", "name": "coal", "values": {"co2_emissions": 1.0}},
            {"type": "Carrier", "name": "gas"},
            {"type": "Bus", "name": "b"},
            {**DEMAND, "values": {"bus": "b", "p_set": 5}},
            {"type": "Generator", "name": "cheap", "values": coal},
            {"type": "Generator", "name": "dear", "values": gas},
            {"type": "GlobalConstraint", "name": "CO2 limit", "values": limit},
        ],
    )
    return call


@pytest.fixture
def swept(small: Any) -> Any:
    sweep(small, 15, 10, -1)
    return small


def sweep(call: Any, *values: float) -> None:
    call("run_sensitivity", **LIMIT, values=list(values))
    call.wait_for_run()


def solve(call: Any) -> None:
    call("optimize")
    call.wait_for_run()


def add(call: Any, block: Any) -> Any:
    return call("edit_report", add=[block])["blocks"][-1]


def kept(call: Any, at: int = -1) -> Any:
    return call("get_report")["blocks"][at]["kept_chart"]


def read_numbers(call: Any, id_: str) -> Any:
    return call("get_report", numbers_of=id_)["numbers"]


def numbers(call: Any, id_: str, key: str = "coal") -> dict[str, float]:
    groups = read_numbers(call, id_)["analysis"]["groups"]
    return {one["case"]: one["total"] for one in groups if one["key"] == key}


def test_the_runs_of_a_sensitivity(swept: Any, session: Session) -> None:
    block = add(swept, RUNS)
    about = block["kept_chart"]
    assert (about["over"], about["compares"]) == ("CO2 limit", ["15", "10"])
    assert (about["is_outdated"], about["missing"]) == (False, "")
    assert numbers(swept, block["id"]) == pytest.approx({"15": 15, "10": 10})
    drawn = read_numbers(swept, block["id"])
    # Also the run without a solution, which leaves a gap.
    statuses = [run["status"] for run in drawn["sensitivity"]["runs"]]
    assert statuses == ["solved", "solved", "failed"]
    assert drawn["group_by"] == "carrier"
    # The numbers of all charts would be too much to read at once.
    assert "answer" not in about

    # The file has them, too, also without the runs.
    swept("save_network", path="a.nc", runs=False)
    swept.confirm(swept("load_network", path="a.nc"))
    assert session.document.batch is None
    assert kept(swept)["is_outdated"] is False
    assert "Run the sensitivity of CO2 limit again" in kept(swept)["missing"]
    assert read_numbers(swept, block["id"]) == drawn
    with pytest.raises(ActionError, match="Run the sensitivity"):
        swept("edit_report", renew=[block["id"]])
    # A title or a note needs no new numbers.
    swept("edit_report", change=[{"id": block["id"], "title": "Less CO2"}])
    assert read_numbers(swept, block["id"]) == drawn


def test_a_chart_of_runs_gets_old_and_is_renewed(swept: Any) -> None:
    id_ = add(swept, RUNS)["id"]
    sweep(swept, 12, 8, 4)
    assert kept(swept)["is_outdated"]
    assert not kept(swept)["missing"]
    assert numbers(swept, id_) == pytest.approx({"15": 15, "10": 10})
    key = kept(swept)["key"]
    swept("edit_report", renew=[id_])
    assert kept(swept)["key"] != key
    assert not kept(swept)["is_outdated"]
    assert numbers(swept, id_) == pytest.approx({"12": 12, "8": 8, "4": 4})
    swept("undo_report")
    assert numbers(swept, id_) == pytest.approx({"15": 15, "10": 10})
    swept("edit_report", renew=[id_])

    # An edit makes it old, but there are no new numbers yet.
    swept("update_components", components=[{**DEMAND, "values": {"p_set": 4}}])
    assert kept(swept)["is_outdated"]
    with pytest.raises(ActionError, match="again to update"):
        swept("edit_report", renew=[id_])
    swept("undo")
    assert not kept(swept)["is_outdated"]


def test_charts_of_several_sensitivities(swept: Any) -> None:
    first = add(swept, RUNS)["id"]
    swept(
        "run_sensitivity",
        type="Generator",
        attribute="marginal_cost",
        change="set",
        values=[20, 60],
        names=["cheap"],
    )
    swept.wait_for_run()
    second = add(swept, RUNS)
    assert second["kept_chart"]["over"] == "marginal_cost of cheap"
    # The first one still holds, although its runs are gone.
    about = kept(swept, 0)
    assert not about["is_outdated"]
    assert "sensitivity of CO2 limit" in about["missing"]
    with pytest.raises(ActionError, match="CO2 limit"):
        swept("edit_report", renew=[first])
    swept("update_components", components=[{**DEMAND, "values": {"p_set": 4}}])
    assert kept(swept, 0)["is_outdated"]


def test_chosen_runs_and_differences(swept: Any) -> None:
    cases = {"runs": ["10", "15"], "difference": "run"}
    id_ = add(swept, {**SUPPLY, "cases": cases})["id"]
    assert numbers(swept, id_) == pytest.approx({"": 5})
    sweep(swept, 15, 12, 10)
    # It had all of them, and still subtracts the same.
    swept("edit_report", renew=[id_])
    assert numbers(swept, id_) == pytest.approx({"15": 5, "12": 2})
    one = add(swept, {**SUPPLY, "cases": {"runs": ["12"]}})
    assert one["kept_chart"]["compares"] == ["12"]
    sweep(swept, 15, 12)
    swept("edit_report", renew=[one["id"]])
    assert kept(swept)["compares"] == ["12"]
    # What is changed asks the same runs again.
    change = {"id": one["id"], "metric": "total_cost", "group_by": "run"}
    swept("edit_report", change=[change])
    found = read_numbers(swept, one["id"])["analysis"]
    assert found["metric"] == "total_cost"
    swept("edit_report", change=[{"id": one["id"], "cases": None, "group_by": None}])
    assert kept(swept) is None


def test_the_stages_of_a_workflow(small: Any) -> None:
    stages = [{"name": "whole"}, {"name": "half", "scale": {"Load": {"p_set": 0.5}}}]
    small("set_workflow", stages=stages)
    small("run_workflow")
    small.wait_for_run()
    block = add(small, {**SUPPLY, "group_by": "run"})
    assert block["kept_chart"]["compares"] == ["whole", "half"]
    with pytest.raises(ActionError, match="only for a sensitivity"):
        add(small, RUNS)


def test_networks_side_by_side(small: Any, session: Session) -> None:
    first = session.document.id
    small("rename_network", network=first, name="Base")
    solve(small)
    second = small("duplicate_network", name="Less")["id"]
    small("update_components", components=[{**DEMAND, "values": {"p_set": 2}}])
    solve(small)
    cases = {
        "networks": [second, first],
        "difference": "network",
        "reference": first,
    }
    block = add(small, {**SUPPLY, "cases": cases})
    id_ = block["id"]
    assert block["cases"]["networks"] == []
    assert block["kept_chart"]["networks"] == ["Less", "Base"]
    assert numbers(small, id_) == pytest.approx({"": -9})
    line = add(
        small, {**SUPPLY, "chart": "time", "cases": {"networks": [first, second]}}
    )
    over_time = read_numbers(small, line["id"])["over_time"]
    assert over_time["cases"] == ["Base", "Less"]
    assert over_time["parts"][0]["values"] == [5, 5, 5]
    demand = {"kind": "chart", "metric": "demand", "group_by": "network"}
    inputs = add(small, demand)["id"]
    assert not kept(small)["is_outdated"]

    small("update_components", components=[{**DEMAND, "values": {"p_set": 3}}])
    # The inputs have changed at once, and the results with the next run.
    assert [kept(small, i)["is_outdated"] for i in range(3)] == [False, False, True]
    solve(small)
    assert kept(small, 0)["is_outdated"]
    small("edit_report", renew=[id_, line["id"], inputs])
    assert numbers(small, id_) == pytest.approx({"": -6})
    assert not any(kept(small, i)["is_outdated"] for i in range(3))

    # Without the other network, it stays as it is.
    small("save_network", path="less.nc")
    small.confirm(small("close_network", network=first))
    assert kept(small, 0)["missing"] == "Open Base to update it."
    small("load_network", path="less.nc")
    assert numbers(small, id_) == pytest.approx({"": -6})
    with pytest.raises(ActionError, match="Open Base"):
        small("edit_report", change=[{"id": id_, "metric": "total_cost"}])
    with pytest.raises(ActionError, match="Open another network"):
        add(small, demand)


def test_a_kept_chart_stays_in_its_scenario(small: Any) -> None:
    small("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    less = {**DEMAND, "values": {"p_set": 2}}
    small("update_components", components=[less], scenario="windy")
    sweep(small, 15, 10)
    small("show_cases", scenarios=["windy"])
    block = add(small, RUNS)
    assert block["cases"]["scenarios"] == ["windy"]
    known = numbers(small, block["id"])
    assert known["15"] == pytest.approx(6)
    small("show_cases", scenarios=["calm"])
    small("edit_report", renew=[block["id"]])
    assert numbers(small, block["id"]) == pytest.approx(known)


def test_what_a_report_cannot_compare(swept: Any, session: Session) -> None:
    own = session.document.id
    pattern = {**SUPPLY, "chart": "days", "cases": {"runs": ["15", "10"]}}
    with pytest.raises(ActionError, match="room for one case"):
        add(swept, pattern)
    with pytest.raises(ActionError, match="no solved run 'x'"):
        add(swept, {**SUPPLY, "cases": {"runs": ["15", "x"]}})
    live = add(swept, SUPPLY)
    assert live["kept_chart"] is None
    with pytest.raises(ActionError, match="follows each run"):
        read_numbers(swept, live["id"])
    with pytest.raises(ActionError, match="nothing to renew"):
        swept("edit_report", renew=[live["id"]])
    swept("new_network")
    other = swept("duplicate_network", name="c")["id"]
    swept("new_network")
    # Two others than the one that has the report.
    cases = {"networks": [own, other]}
    others = add(swept, {"kind": "chart", "metric": "demand", "cases": cases})
    assert len(kept(swept)["networks"]) == 2
    assert not kept(swept)["is_outdated"]
    with pytest.raises(ActionError, match="Go there"):
        swept("show_report_block", id=others["id"], in_analyze=True)
    with pytest.raises(ActionError, match="at least two solved runs"):
        add(swept, RUNS)


def test_a_comparison_of_two_runs(swept: Any) -> None:
    pair = {"before": {"run": "15"}, "after": {"run": "10"}}
    block = add(swept, {"kind": "comparison", **pair})
    assert (block["before"]["run"], block["after"]["run"]) == ("15", "10")
    assert "15" in str(block["kept"]["topics"])
    assert not block["kept"]["is_outdated"]
    sweep(swept, 15, 10, 5)
    assert swept("get_report")["blocks"][-1]["kept"]["is_outdated"]
    swept("edit_report", renew=[block["id"]])
    assert not swept("get_report")["blocks"][-1]["kept"]["is_outdated"]
    # Both are in this network, so nobody has to name it.
    change = {"id": block["id"], "before": {"run": "15"}, "after": {"run": "5"}}
    again = swept("edit_report", change=[change])["blocks"][-1]
    assert again["after"]["run"] == "5"


def test_a_comparison_of_an_older_file(call: Any, session: Session) -> None:
    kept = {
        "networks": ["A", "B"],
        "own": 1,
        "runs": ["x", None],
        "process": "gone",
        "ids": [1, 2],
        "states": [1, 2],
        "topics": [],
        "note": "Fine",
    }
    block = {"kind": "comparison", "id": "a", "before": {}, "after": {}, "kept": kept}
    session.note("report", {"title": "", "blocks": [block]})
    found = call("get_report")["blocks"][0]["kept"]
    assert (found["networks"][0], found["note"]) == ("A", "Fine")
    assert found["missing"] == "Open A to update it."


@pytest.mark.parametrize("broken", [{}, [], 0, {"marks": []}])
def test_a_broken_chart(swept: Any, session: Session, broken: Any) -> None:
    id_ = add(swept, RUNS)["id"]
    note = session.notes["report"]
    block = note["blocks"][0]
    session.note("report", {**note, "blocks": [{**block, "kept": broken}]})
    assert swept("get_report")["blocks"] == []
    answer = {**block["kept"], "answer": {"analysis": 1}}
    session.note("report", {**note, "blocks": [{**block, "kept": answer}]})
    assert len(swept("get_report")["blocks"]) == 1
    with pytest.raises(ActionError, match="damaged"):
        read_numbers(swept, id_)


@pytest.mark.parametrize("broken", [{"networks": ["A", "B"]}, {"networks": 3}])
def test_a_broken_comparison_of_an_older_file(
    call: Any, session: Session, broken: Any
) -> None:
    blocks = [{"kind": "comparison", "kept": broken}, {"kind": "text", "text": "Fine"}]
    session.note("report", {"title": "", "blocks": blocks})
    assert [block["kind"] for block in call("get_report")["blocks"]] == ["text"]


def test_a_renewed_chart_shows_the_same_run(swept: Any, session: Session) -> None:
    first = session.document.id
    second = swept("duplicate_network", name="Copy")["id"]
    both = {**SUPPLY, "cases": {"networks": [first, second]}}

    # One shows a run, which stays when the views show the network itself again.
    swept("show_cases", networks=[first], runs=["10"])
    of_run = add(swept, both)
    assert "10" in of_run["kept_chart"]["compares"]
    before = numbers(swept, of_run["id"])
    assert sorted(before.values()) == pytest.approx([10, 15])
    swept("show_cases", networks=[first], runs=[])
    swept("edit_report", renew=[of_run["id"]])
    assert numbers(swept, of_run["id"]) == pytest.approx(before)

    # The other way around: a new sensitivity shows its first run by itself.
    base = add(swept, both)["id"]
    pair = {"before": {"network": first}, "after": {"network": second}}
    said = add(swept, {"kind": "comparison", **pair})["id"]
    sweep(swept, 12, 8)
    assert session.shown_run(session.document) == "12"
    swept("edit_report", renew=[base, said])
    assert list(numbers(swept, base).values()) == pytest.approx([15, 15])
    assert swept("get_report")["blocks"][-1]["before"]["run"] is None
    # That is still what the views show.
    assert session.shown_run(session.document) == "12"
    # The run 10 is gone, and no other takes its place.
    with pytest.raises(ActionError, match="no run 10 any more"):
        swept("edit_report", renew=[of_run["id"]])


def test_a_chosen_run_that_is_gone(swept: Any) -> None:
    one = add(swept, {**SUPPLY, "cases": {"runs": ["10"]}})["id"]
    cases = {"runs": ["15", "10"], "difference": "run"}
    difference = add(swept, {**SUPPLY, "cases": cases})["id"]
    sweep(swept, 14, 9)
    for at, (id_, run) in enumerate([(one, "10"), (difference, "15")]):
        assert kept(swept, at)["is_outdated"]
        assert f"no run {run} any more" in kept(swept, at)["missing"]
        with pytest.raises(ActionError, match=f"no run {run} any more"):
            swept("edit_report", renew=[id_])


def test_other_inputs_are_seen_in_another_session_and_in_a_copy(
    swept: Any, session: Session
) -> None:
    swept("rename_network", network=session.document.id, name="Base")
    add(swept, RUNS)
    swept("duplicate_network", name="Copy")
    add(swept, {"kind": "chart", "metric": "demand", "group_by": "network"})
    more = {**DEMAND, "values": {"p_set": 6}}

    def outdated() -> list[bool]:
        return [kept(swept, at)["is_outdated"] for at in range(2)]

    assert outdated() == [False, False]
    swept("update_components", components=[more])
    assert outdated() == [True, True]
    swept("undo")
    assert outdated() == [False, False]
    swept("save_network", path="copy.nc")
    swept("load_network", path="copy.nc")
    assert outdated() == [False, False]
    # A colour changes nothing.
    coal = {"type": "Carrier", "name": "coal", "values": {"color": "red"}}
    swept("update_components", components=[coal])
    assert outdated() == [False, False]
    swept("update_components", components=[more])
    assert outdated() == [True, True]


def test_sensitivities_with_the_same_title(swept: Any) -> None:
    cost = {"type": "Generator", "attribute": "marginal_cost", "names": ["cheap"]}
    swept("run_sensitivity", **cost, change="set", values=[20, 60])
    swept.wait_for_run()
    id_ = add(swept, RUNS)["id"]
    swept("run_sensitivity", **cost, change="multiply", values=[1, 3])
    swept.wait_for_run()
    assert not kept(swept)["is_outdated"]
    with pytest.raises(ActionError, match="Run the sensitivity"):
        swept("edit_report", renew=[id_])


def test_a_change_leaves_nothing_behind(swept: Any) -> None:
    group = {"group": "carrier", "label": "coal"}
    id_ = add(swept, {**RUNS, "in_groups": [group]})["id"]
    change = {"id": id_, "metric": "demand", "chart": "bars", "components": None}
    changed = swept("edit_report", change=[change])["blocks"][0]
    assert (changed["cases"], changed["in_groups"]) == (None, None)


BUDGET = """
parameters:
  generators_energy_budget:
    description: most energy
    dims: [generator]
    missing: absent
constraints:
  generators_within_budget:
    description: keep to it
    dims: [scenario, generator]
    expression: sum(generators_p, over=snapshot) <= generators_energy_budget
"""


def test_another_value_of_an_own_constraint(small: Any) -> None:
    values = {"generators_energy_budget": {"cheap": 12}}
    small("set_override", name="budget", definition=BUDGET)
    small("set_override", name="budget", values=values)
    sweep(small, 15, 14)
    add(small, RUNS)
    small("save_network", path="b.nc", runs=False)
    small("load_network", path="b.nc")
    assert not kept(small)["is_outdated"]
    values = {"generators_energy_budget": {"cheap": 3}}
    small("set_override", name="budget", values=values)
    assert kept(small)["is_outdated"]


def test_what_was_varied_has_another_name(swept: Any) -> None:
    cost = {"type": "Generator", "attribute": "marginal_cost", "change": "set"}
    swept("run_sensitivity", **cost, names=["cheap"], values=[20, 60])
    swept.wait_for_run()
    add(swept, RUNS)
    renamed = {"type": "Generator", "name": "cheap", "new_name": "plant"}
    swept("update_components", components=[renamed])
    assert "There is no cheap any more" in kept(swept)["missing"]


def test_kept_charts_open_in_analyze(swept: Any, session: Session) -> None:
    def opened(id_: str) -> tuple[Any, Any]:
        swept("show_report_block", id=id_, in_analyze=True)
        chart = list(session.view_requests)[-2]["arguments"]
        return chart, session.cases

    runs = add(swept, {**RUNS, "id": "runs"})["id"]
    chart, cases = opened(runs)
    # One of the three has no solution.
    assert (chart["chart"], len(cases.runs)) == ("runs", 2)

    # Another network that is shown first, and the report belongs to this one.
    own = session.document.id
    other = swept("duplicate_network", name="Less")["id"]
    solve(swept)
    swept("show_cases", networks=[own])
    both = {"networks": [other, own], "difference": "network", "reference": own}
    add(swept, {**SUPPLY, "id": "both", "cases": both})
    # What was compared before does not matter.
    swept("show_cases", networks=[], runs=[])
    _, cases = opened("both")
    assert sorted(cases.networks) == [own, other]
    assert (cases.difference, cases.reference) == ("network", own)
    assert session.document.id == own
    add(swept, {**SUPPLY, "id": "one"})
    _, cases = opened("one")
    assert (cases.networks, cases.difference) == ([own], None)
