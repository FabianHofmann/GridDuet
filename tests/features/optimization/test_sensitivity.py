"""One optimization for each of several values, whose results are cases."""

import time
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np
import pypsa
import pytest

from gridduet.core import sweep as sweeping
from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.results.report.report import current_run

CHEAPER = {"type": "Generator", "name": "dear", "values": {"marginal_cost": 45}}
LIMIT = {"type": "GlobalConstraint", "attribute": "constant", "change": "set"}


@pytest.fixture
def small(call: Any) -> Any:
    """In 3 hours, demand is 15 MWh. Coal costs 20 and emits 1 t for each, gas costs 50
    and emits 0.4 t. So 15 t cost 300, 10 t cost 550, 6 t cost 750 and 3 t are too few.
    """
    call("new_network", hours=3)
    bus = {"bus": "b"}
    call(
        "create_components",
        components=[
            {"type": "Carrier", "name": "coal", "values": {"co2_emissions": 1.0}},
            {"type": "Carrier", "name": "gas", "values": {"co2_emissions": 0.4}},
            {"type": "Bus", "name": "b"},
            {"type": "Load", "name": "l", "values": {**bus, "p_set": 5}},
            {
                "type": "Generator",
                "name": "cheap",
                "values": {
                    **bus,
                    "carrier": "coal",
                    "p_nom": 10,
                    "marginal_cost": 20,
                },
            },
            {
                "type": "Generator",
                "name": "dear",
                "values": {**bus, "carrier": "gas", "p_nom": 90, "marginal_cost": 50},
            },
            {
                "type": "GlobalConstraint",
                "name": "CO2 limit",
                "values": {
                    "carrier_attribute": "co2_emissions",
                    "sense": "<=",
                    "constant": 15,
                },
            },
        ],
    )
    return call


@pytest.fixture
def swept(small: Any) -> Any:
    small("run_sensitivity", **LIMIT, values=[15, 10, 6, 3])
    small.wait_for_run()
    return small


def names(n: Any) -> dict[str, float]:
    return dict(n.global_constraints.constant)


def test_each_value_has_its_results(swept: Any, session: Session) -> None:
    run = session.run
    assert run is not None
    assert run.status == "solved"
    assert run.message == "CO2 limit: 3 of 4 solved, 1 without a solution."
    # The network stays as it is, so that there is nothing to undo or to apply.
    assert names(session.network) == {"CO2 limit": 15}
    found = swept("get_sensitivity")
    assert (found["title"], found["unit"], found["now"]) == ("CO2 limit", "t", "15")
    costs = [each["total_cost"] for each in found["results"]]
    assert costs[:3] == pytest.approx([300, 550, 750])
    assert costs[3] is None
    assert "infeasible" in found["results"][3]["message"]
    assert found["tighter"] == "less"
    assert found["results"][1]["shadow_price"] == pytest.approx(50)
    assert found["emissions_of"] is None
    log = "\n".join(swept("get_solver_log", limit=5000)["lines"])
    assert "=== 10 ===" in log


def test_the_run_with_the_present_value_is_that_of_the_network(
    swept: Any, session: Session
) -> None:
    assert session.solved is not None
    assert session.solved.objective == pytest.approx(300)
    state = swept("get_state")
    assert state["networks"][0]["status"] == "solved"
    assert not state["sensitivity"]["is_apart"]
    assert not state["sensitivity"]["outdated"]
    swept("save_network", path="own.nc")
    # The file has the runs, so nobody has to confirm that they go.
    swept("load_network", path="own.nc")
    assert swept("get_statistics")["total_cost"] == pytest.approx(300)
    state = swept("get_state")
    assert not state["sensitivity"]["is_apart"]
    assert state["results"]["run"] is None


def test_all_runs_are_compared_and_one_is_shown(swept: Any, session: Session) -> None:
    results = swept("get_state")["results"]
    assert results["run"] == "15"
    assert results["cases"]["runs"] == ["15", "10", "6"]
    found = swept("get_analysis", metric="total_cost")
    assert found["cases"] == ["15", "10", "6"]
    assert found["totals"] == pytest.approx([300, 550, 750])

    before = swept("get_state")["results"]["id"]
    swept("show_cases", runs=["10"])
    results = swept("get_state")["results"]
    assert results["run"] == "10"
    assert results["id"] != before
    assert swept("get_statistics")["total_cost"] == pytest.approx(550)
    assert swept("get_statistics")["previous"] is None
    assert swept("get_results")["objective"] == pytest.approx(550)
    assert swept("get_results", step="6")["objective"] == pytest.approx(750)
    # Grouped by the runs, it has all of them.
    found = swept("get_analysis", metric="total_cost", group_by="run")
    assert [group["label"] for group in found["groups"]] == ["15", "10", "6"]
    labels = {
        each["key"]: each["label"]
        for each in swept("get_analysis_choices")["groupings"]
    }
    assert labels["run"] == "CO2 limit"

    with pytest.raises(ActionError, match="no solved run '3'"):
        swept("show_cases", runs=["3"])
    # Without a choice, it is the network itself.
    swept("show_cases", runs=[])
    assert swept("get_state")["results"]["run"] is None
    assert swept("get_statistics")["total_cost"] == pytest.approx(300)


def test_differences_to_the_first_chosen_run(swept: Any) -> None:
    swept("show_cases", runs=["10", "15", "6"], difference="run")
    found = swept("get_analysis", metric="total_cost")
    assert found["relative_to"] == "10"
    assert dict(zip(found["cases"], found["totals"], strict=True)) == pytest.approx(
        {"15": -250, "6": 200}
    )
    said = swept("explain_changes")
    assert [said["before"]["run"], said["after"]["run"]] == ["10", "15"]
    said = swept("explain_changes", before={"run": "6"}, after={"run": "15"})
    assert any(topic["topic"] == "inputs" for topic in said["topics"])
    swept("show_changes")


def test_the_chart_over_the_value(swept: Any) -> None:
    shown = swept("show_statistics", metric="supply", chart="runs")
    assert shown["arguments"]["chart"] == "runs"
    with pytest.raises(ActionError, match="only for bars, table and map"):
        swept("show_statistics", metric="supply", chart="runs", split_by="carrier")
    with pytest.raises(ActionError, match="cannot be grouped by run"):
        swept("show_statistics", metric="supply", chart="runs", group_by="run")
    with pytest.raises(ActionError, match="only for results"):
        swept("show_statistics", metric="demand", chart="runs")


def test_it_needs_a_sensitivity(small: Any) -> None:
    small("optimize")
    small.wait_for_run()
    assert small("get_sensitivity") is None
    with pytest.raises(ActionError, match="run_sensitivity"):
        small("show_statistics", metric="supply", chart="runs")
    with pytest.raises(ActionError, match="none, see run_sensitivity"):
        small("show_cases", runs=["15"])


def test_a_run_becomes_a_network(swept: Any, session: Session) -> None:
    first = session.document
    assert first.batch is not None
    times = ["2030-01-01T00:00:00", "2030-01-01T00:01:00"]
    first.batch.runs[1].solved_at, first.solved_at = times
    copy = swept("duplicate_network", run="10")
    assert session.document.solved_at == times[0]
    assert copy["name"].endswith("CO2 limit 10")
    assert copy["status"] == "solved"
    assert copy["unsaved_changes"]
    assert session.document is not first
    assert names(session.network) == {"CO2 limit": 10}
    assert swept("get_statistics")["total_cost"] == pytest.approx(550)
    assert swept("get_state")["sensitivity"] is None
    swept("save_network", path="ten.nc")
    # Both networks beside each other, the first one with a run.
    swept("show_cases", networks=[first.id, copy["id"]], runs=["6"])
    assert swept("get_analysis", metric="total_cost")["totals"] == pytest.approx(
        [750, 550]
    )


def test_without_the_present_value(small: Any, session: Session) -> None:
    small("run_sensitivity", **LIMIT, values=[10, 6])
    small.wait_for_run()
    state = small("get_state")
    assert state["sensitivity"]["now"] is None
    assert state["networks"][0]["status"] == "unsolved"
    # There are no other results, so a run is always shown.
    small("show_cases", runs=[])
    assert small("get_state")["results"]["run"] == "10"
    assert session.solved is None
    small("optimize")
    small.wait_for_run()
    state = small("get_state")
    assert state["results"]["run"] is None
    assert state["results"]["cases"]["runs"] == []
    assert state["sensitivity"]["is_apart"]
    assert small("get_statistics")["total_cost"] == pytest.approx(300)


def test_an_edit_makes_the_runs_outdated(swept: Any) -> None:
    demand = {"type": "Load", "name": "l", "values": {"p_set": 4}}
    swept("update_components", components=[demand])
    state = swept("get_state")
    assert state["sensitivity"]["outdated"]
    assert state["results"]["outdated"]
    swept("undo")
    assert not swept("get_state")["sensitivity"]["outdated"]


def test_multiply_the_cost_of_a_technology(small: Any, session: Session) -> None:
    small(
        "run_sensitivity",
        type="Generator",
        attribute="marginal_cost",
        change="multiply",
        values=[2, 1, 0.5],
        names=["cheap"],
        actor="agent",
    )
    small.wait_for_run()
    found = small("get_sensitivity")
    assert [run["name"] for run in found["runs"]] == ["× 2", "× 1", "× 0.5"]  # noqa: RUF001
    assert found["title"] == "marginal_cost of cheap"
    assert found["now"] == "× 1"  # noqa: RUF001
    assert [each["total_cost"] for each in found["results"]] == pytest.approx(
        [600, 300, 150]
    )
    assert found["technology"]["label"] == "coal"
    # The CO2 limit was not varied, so its use is a result.
    assert found["emissions_of"] == "CO2 limit"
    assert (found["emissions_label"], found["emissions_unit"]) == ("CO2", "t")
    assert found["results"][0]["emissions"] == pytest.approx(15)
    assert found["results"][0]["shadow_price"] is None
    assert session.log[-1].actor == "agent"


def test_in_one_scenario(small: Any) -> None:
    small("set_scenarios", weights={"calm": 0.5, "peak": 0.5})
    load = {"type": "Load", "attribute": "p_set", "change": "set"}
    small("run_sensitivity", **load, values=[5, 6], scenario="peak")
    small.wait_for_run()
    assert small.session.run.status == "solved", small.session.run.message
    assert small("get_sensitivity")["now"] == "5"
    small("show_cases", scenarios=["peak", "calm"])
    found = small("get_analysis", metric="supply")
    assert found["cases"] == ["5, peak", "5, calm", "6, peak", "6, calm"]
    assert found["totals"] == pytest.approx([15, 15, 18, 15])
    with pytest.raises(ActionError, match="no scenario 'storm'"):
        small("run_sensitivity", **load, values=[5, 6], scenario="storm")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"values": [1]}, "Give 2 to 25 values"),
        ({"values": list(range(26))}, "Give 2 to 25 values"),
        ({"values": [1, 1.0]}, "twice"),
        ({"values": [1, float("inf")]}, "finite"),
        ({"attribute": "sense"}, "no input number"),
        ({"names": ["none"]}, "none"),
        ({"type": "Line"}, "There is no Line"),
        ({"solver": "abacus"}, "not installed"),
    ],
)
def test_what_does_not_work_starts_no_run(
    small: Any, session: Session, changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(ActionError, match=message):
        small("run_sensitivity", **{**LIMIT, "values": [15, 10], **changes})
    assert session.run is None
    assert session.document.batch is None


def test_cancel_keeps_what_is_solved(small: Any, session: Session) -> None:
    small("run_sensitivity", **LIMIT, values=[15, *range(14, 6, -1)])
    run = session.run
    assert run is not None
    with pytest.raises(ActionError, match="running already"):
        small("optimize")
    while run.steps[1].status != "solved":
        assert run.status == "running", run.message
    small("cancel_optimization")
    assert run.message.startswith("Cancelled. ")
    assert run.steps[-1].status == "cancelled"
    state = small("get_state")
    assert state["results"]["cases"]["runs"][:2] == ["15", "14"]


def test_all_runs_without_a_solution(small: Any, session: Session) -> None:
    small("run_sensitivity", **LIMIT, values=[2, 1])
    small.wait_for_run()
    assert session.run is not None
    assert session.run.status == "failed"
    assert "0 of 2 solved" in session.run.message
    assert small("get_state")["results"] is None
    assert small("get_sensitivity")["results"][0]["total_cost"] is None


def test_labels_and_shapes_reach_the_runs(swept: Any) -> None:
    swept("edit_group", name="region", labels={"north": {}})
    swept(
        "assign_group",
        group="region",
        label="north",
        components=[{"type": "Bus", "name": "b"}],
    )
    assert not swept("get_state")["sensitivity"]["outdated"]
    swept("show_cases", runs=["10"])
    found = swept("get_analysis", metric="supply", group_by="region")
    assert [group["label"] for group in found["groups"]] == ["north"]


def test_a_report_compares_runs(swept: Any) -> None:
    chart = {"kind": "chart", "metric": "supply", "cases": {"runs": ["15", "10"]}}
    swept("start_report")
    found = swept("edit_report", add=[chart, {"kind": "comparison"}])
    of_chart, in_words = found["blocks"][-2:]
    assert of_chart["kept_chart"]["compares"] == ["15", "10"]
    # Without a choice, it is about the runs that the views compare.
    assert [in_words[side]["run"] for side in ("before", "after")] == ["15", "10"]


def test_closing_a_network_with_runs_asks(swept: Any, session: Session) -> None:
    first = session.document.id
    swept("save_network", path="own.nc", runs=False)
    session.document.saving and session.document.saving.done.wait()
    swept("new_network")
    asked = swept("close_network", network=first)
    assert "the runs of the sensitivity" in asked["reason"]


def test_runs_chosen_before_the_last_one_stay_chosen(
    swept: Any, session: Session
) -> None:
    document = session.document
    assert document.batch is not None
    assert session.cases.runs == ["15", "10", "6"]
    swept("show_cases", runs=["10"])
    # As if the last value were still to come.
    session._finish_batch(document, document.batch, is_shown=True)
    assert session.cases.runs == ["10"]
    # The next sensitivity has other runs, even if some have the same name.
    swept("run_sensitivity", **LIMIT, values=[15, 10])
    assert session.cases.runs == []
    swept.wait_for_run()
    assert session.cases.runs == ["15", "10"]


def wait_for(document: Any) -> None:
    deadline = time.monotonic() + 60
    while document.run.status in {"queued", "running"}:
        assert time.monotonic() < deadline
        time.sleep(0.05)


@pytest.mark.parametrize("tool", ["optimize", "run_sensitivity"])
def test_a_run_of_a_hidden_network_changes_nothing_in_the_shown_one(
    swept: Any, session: Session, tool: str
) -> None:
    first = session.document
    swept("duplicate_network")
    hidden = session.document
    arguments = {**LIMIT, "values": [12, 10, 6]} if tool == "run_sensitivity" else {}
    swept(tool, **arguments)
    swept("show_cases", networks=[first.id])
    swept("show_cases", runs=["6", "10"])
    before = (session.cases, session.shown_run(first))
    wait_for(hidden)
    assert session.document is first
    assert (session.cases, session.shown_run(first)) == before
    assert before[1] == "6"
    if tool == "run_sensitivity":
        # Without a choice, nothing is chosen either.
        swept("show_cases", networks=[hidden.id])
        swept(tool, **arguments)
        swept("show_cases", networks=[first.id], runs=[])
        wait_for(hidden)
        assert session.cases.runs == []


def test_the_co2_of_the_shown_period(small: Any) -> None:
    small("set_investment_periods", years=[2030, 2040], last_period_years=5)
    # This one is for all periods, and does not fit to the numbers of one.
    always = {"type": "GlobalConstraint", "name": "CO2 limit"}
    small("update_components", components=[{**always, "values": {"constant": 1000}}])
    small(
        "create_components",
        components=[
            {
                "type": "GlobalConstraint",
                "name": f"c{year}",
                "values": {
                    "carrier_attribute": "co2_emissions",
                    "sense": "<=",
                    "constant": most,
                    "investment_period": year,
                },
            }
            for year, most in [(2030, 90), (2040, 40)]
        ],
    )
    load = {"type": "Load", "attribute": "p_set", "change": "multiply"}
    small("run_sensitivity", **load, values=[1, 1.1])
    small.wait_for_run()
    for year, most in [(2030, 90), (2040, 40)]:
        small("show_cases", periods=[year])
        found = small("get_sensitivity")
        assert found["emissions_of"] == f"c{year}"
        assert found["results"][0]["emissions"] == pytest.approx(most)


def test_only_a_limit_of_emissions_counts_tonnes(small: Any, session: Session) -> None:
    # This carrier_attribute is the default of each type of limit.
    session.network.global_constraints["type"] = "transmission_expansion_cost_limit"
    setup = sweeping.Setup("GlobalConstraint", "constant", "set", [1, 2])
    assert sweeping.unit(session.network, setup) == ""


def test_other_emissions_than_co2(small: Any, session: Session) -> None:
    n = session.network
    n.carriers["nox_emissions"] = [2.0, 0.0]
    n.global_constraints["carrier_attribute"] = "nox_emissions"
    n.global_constraints["constant"] = 1000.0
    setup = sweeping.Setup("GlobalConstraint", "constant", "set", [1, 2])
    assert sweeping.unit(n, setup) == "", "nobody has said it"
    cost = {"type": "Generator", "attribute": "marginal_cost", "names": ["cheap"]}
    small("run_sensitivity", **cost, change="set", values=[20, 60])
    small.wait_for_run()
    found = small("get_sensitivity")
    assert (found["emissions_of"], found["emissions_label"]) == ("CO2 limit", "nox")
    assert found["emissions_unit"] == ""
    assert [run["emissions"] for run in found["results"]] == pytest.approx([30, 0])


def test_names_have_no_exponent() -> None:
    assert sweeping.name_of("set", 1e11) == "100,000,000,000"
    assert sweeping.name_of("set", 1e-5) == "0.00001"
    assert sweeping.name_of("add", -2.5) == "-2.5"
    assert sweeping.name_of("add", 1000) == "+1,000"


def test_a_sensitivity_that_waits_has_the_inputs_of_its_start(
    small: Any, session: Session
) -> None:
    limit = {"type": "GlobalConstraint", "name": "CO2 limit"}
    first = session.document
    small("duplicate_network", name="Second")
    second = session.document
    small("duplicate_network", name="Third")
    third = session.document
    small("duplicate_network", name="Fourth")
    fourth = session.document
    small("show_cases", networks=[first.id])
    small("optimize")
    for document in (second, third, fourth):
        small("show_cases", networks=[document.id])
        run = small("run_sensitivity", **LIMIT, values=[15, 10])
        assert run["status"] == "queued"
    small("cancel_optimization")
    small("show_cases", networks=[second.id])
    small("update_components", components=[{**limit, "values": {"constant": 10}}])
    info = small("get_state")["sensitivity"]
    assert not info["outdated"]
    # What it is about can also be gone by then.
    small("show_cases", networks=[third.id])
    session.network.remove("GlobalConstraint", "CO2 limit")
    for document in (first, second, third, fourth):
        wait_for(document)
    assert second.batch is not None
    assert (second.batch.now, second.batch_outdated) == ("10", False)
    assert second.solved.objective == pytest.approx(550)
    assert third.run.status == "failed"
    assert "There is no GlobalConstraint" in third.run.message
    assert third.batch is None and fourth.batch is None


def test_a_sensitivity_that_waits_follows_names_and_keeps_the_one_before(
    small: Any, session: Session
) -> None:
    limit = {"type": "GlobalConstraint", "name": "CO2 limit"}
    first = session.document
    small("duplicate_network")
    small("run_sensitivity", **LIMIT, values=[12, 10])
    small.wait_for_run()
    earlier = session.document.batch
    small("show_cases", networks=[first.id])
    small("optimize")
    second_id = session.documents[1].id
    small("show_cases", networks=[second_id])
    small("run_sensitivity", **LIMIT, values=[15, 11], names=["CO2 limit"])
    assert small("get_state")["results"] is None
    small("cancel_optimization")
    assert session.document.batch is earlier
    assert small("get_sensitivity")["results"][0]["status"] == "solved"

    small("run_sensitivity", **LIMIT, values=[15, 11], names=["CO2 limit"])
    small("update_components", components=[{**limit, "new_name": "Cap"}])
    cap = {"type": "GlobalConstraint", "name": "Cap", "values": {"constant": 11}}
    small("update_components", components=[cap])
    info = small("get_state")["sensitivity"]
    assert (info["title"], info["now"]) == ("Cap", "11")
    small.wait_for_run()
    assert session.run is not None and session.run.status == "solved"
    assert session.document.batch is not None
    assert session.document.batch.before is None
    assert session.document.solved.global_constraints.constant["Cap"] == 11


def test_a_scenario_that_is_gone_when_it_starts(small: Any, session: Session) -> None:
    small("optimize")
    small("duplicate_network")
    small("set_scenarios", weights={"calm": 0.5, "peak": 0.5})
    load = {"type": "Load", "attribute": "p_set", "change": "set", "scenario": "peak"}
    small("run_sensitivity", **load, values=[4, 5])
    small("undo")
    small.wait_for_run()
    assert session.run is not None
    assert session.run.status == "failed"
    assert "There is no scenario 'peak'" in session.run.message


@pytest.fixture
def waiting(small: Any, session: Session) -> Any:
    """The CO2 limit is varied once the optimization of another network has ended."""
    first = session.document
    small("duplicate_network")
    second = session.document
    small("show_cases", networks=[first.id])
    small("optimize")
    small("show_cases", networks=[second.id])
    small("run_sensitivity", **LIMIT, values=[15, 11], names=["CO2 limit"])
    assert second.is_queued
    return small


def test_only_a_name_that_counts_is_followed(waiting: Any, session: Session) -> None:
    limit = {"type": "GlobalConstraint", "name": "CO2 limit", "new_name": "Cap"}
    # The second one is refused, so that the first one is not renamed either.
    taken = {"type": "Generator", "name": "cheap", "new_name": "dear"}
    with pytest.raises(ActionError):
        waiting("update_components", components=[limit, taken])
    batch = session.document.batch
    assert batch is not None and batch.setup.names == ["CO2 limit"]
    # The human has not applied this one.
    session.preview = True
    waiting("get_state", actor="agent")
    waiting("update_components", actor="agent", components=[limit])
    assert session.proposal is not None
    assert batch.setup.names == ["CO2 limit"]
    waiting.wait_for_run()
    assert session.run is not None and session.run.status == "solved"
    assert batch.title == "CO2 limit"


def reopen(call: Any, path: str = "runs.nc", **how: Any) -> Any:
    """Save the network and open it like in another session."""
    call("save_network", path=path, **how)
    other = type(call)(Session(call.session.workspace))
    other("load_network", path=path)
    return other


def test_a_file_has_the_runs(swept: Any, session: Session) -> None:
    before = swept("get_sensitivity")
    other = reopen(swept)
    found = other("get_sensitivity")
    assert {**found, "id": 0} == {**before, "id": 0}
    other("show_cases", runs=["10", "6"])
    assert other("get_state")["results"]["cases"]["runs"] == ["10", "6"]
    analysis = other("get_analysis", metric="total_cost")
    assert analysis["totals"] == pytest.approx([550, 750])
    for name, n in session.document.runs.items():
        read = other.session.document.runs[name]
        assert read.objective == n.objective
        assert names(read) == names(n)
        for attribute in ("p", "marginal_cost"):
            series = n.c.generators.dynamic[attribute]
            assert series.equals(read.c.generators.dynamic[attribute][series.columns])
    # A run opens as a network from there, too.
    other("duplicate_network", run="6")
    assert names(other.session.network) == {"CO2 limit": 6}

    # Nothing is lost if it closes, and the runs stay in the next file.
    other = reopen(reopen(swept), "again.nc")
    assert len(other.session.document.runs) == 3
    assert other("load_network", path="again.nc")["name"]


def test_plain_pypsa_opens_a_file_with_runs(swept: Any, session: Session) -> None:
    swept("save_network", path="runs.nc")
    swept("save_network", path="plain.nc", runs=False)
    runs, plain = (
        pypsa.Network(session.workspace / name) for name in ("runs.nc", "plain.nc")
    )
    assert runs.objective == plain.objective == pytest.approx(300)
    assert names(runs) == {"CO2 limit": 15}
    assert runs.c.generators.dynamic.p.equals(plain.c.generators.dynamic.p)


def test_inputs_are_in_a_file_only_once(small: Any, session: Session) -> None:
    session.network.c.loads.dynamic["p_set"] = session.network.get_switchable_as_dense(
        "Load", "p_set"
    ) + np.array([[0.0], [1.0], [2.0]])
    session.mark_changed()
    small("run_sensitivity", **LIMIT, values=[18, 12])
    small.wait_for_run()
    small("save_network", path="runs.nc")
    with netCDF4.Dataset(session.workspace / "runs.nc") as root:
        assert "loads_t_p_set" in root.variables
        for run in root["gridduet_runs"].groups.values():
            assert "loads_t_p_set" not in run.variables
        assert "global_constraints_constant" in root["gridduet_runs/1"].variables


def test_a_file_can_leave_out_the_runs(swept: Any) -> None:
    assert swept("get_state")["network"]["saves_runs"]
    other = reopen(swept, runs=False)
    assert other("get_state")["sensitivity"] is None
    said = swept("get_state")["log"][-1]["summary"]
    assert said == "Save as 'runs.nc', without the runs"
    # That stays, until someone says otherwise.
    assert not swept("get_state")["network"]["saves_runs"]
    swept("save_network")
    asked = swept("load_network", path="runs.nc")
    assert "the runs of the sensitivity" in asked["reason"]
    swept.confirm(asked, approve=False)
    swept("save_network", runs=True)
    assert "status" not in swept("load_network", path="runs.nc")
    assert swept("get_state")["sensitivity"]


def test_runs_stay_in_the_file_when_the_network_changes(swept: Any) -> None:
    swept("update_components", components=[CHEAPER])
    other = reopen(swept)
    state = other("get_state")
    assert state["sensitivity"]["outdated"]
    assert state["results"]["outdated"]
    assert state["results"]["run"] == "15"
    costs = [each["total_cost"] for each in other("get_sensitivity")["results"]]
    assert costs[:3] == pytest.approx([300, 550, 750])


def test_runs_apart_from_the_network_stay_apart(small: Any) -> None:
    small("optimize")
    small.wait_for_run()
    small("run_sensitivity", **LIMIT, values=[10, 6])
    small.wait_for_run()
    state = reopen(small)("get_state")
    assert (state["sensitivity"]["now"], state["sensitivity"]["is_apart"]) == (
        None,
        True,
    )
    assert not state["sensitivity"]["outdated"]


def test_a_file_has_the_runs_that_are_complete(swept: Any, session: Session) -> None:
    batch = session.document.batch
    assert batch is not None
    batch.runs[2].step.status, batch.runs[2].solved = "running", None
    batch.runs[3].step.status = "waiting"
    found = reopen(swept)("get_state")["sensitivity"]["runs"]
    assert [each["status"] for each in found] == [
        "solved",
        "solved",
        "cancelled",
        "cancelled",
    ]
    # The rest comes later, and is not in the file then.
    batch.runs[2].step.status, batch.runs[2].solved = "solved", session.solved
    asked = swept("load_network", path="runs.nc")
    assert "the runs of the sensitivity" in asked["reason"]


@pytest.mark.parametrize("damage", ["version", "text", "variables", "stray", "none"])
def test_a_network_opens_without_runs_that_are_damaged(
    swept: Any, session: Session, damage: str
) -> None:
    swept("save_network", path="runs.nc")
    file: Path = session.workspace / "runs.nc"
    with netCDF4.Dataset(file, "a") as root:
        about = root["gridduet_runs"].variables["about"]
        text = str(about[...])
        about[...] = {
            "version": text.replace('"version":1', '"version":2'),
            "text": "{",
            "variables": text.replace('"generators_t_p":"1"', '"generators_t_p":"9"'),
            "none": text.replace('"snapshots":', '"snapshot":'),
            "stray": text.replace('"values":[15.0,', '"values":['),
        }[damage]
        assert str(about[...]) != text
    other = type(swept)(Session(session.workspace))
    other("load_network", path="runs.nc")
    state = other("get_state")
    assert state["sensitivity"] is None
    assert state["results"]["objective"] == pytest.approx(300)
    log = [each for each in state["log"] if each["outcome"] == "failed"]
    assert "Read the runs in 'runs.nc'" in log[0]["summary"]
    assert state["network"]["unread_runs"]
    # A newer app could still read them.
    asked = other("save_network")
    assert "cannot be read" in asked["reason"]
    other.confirm(asked)
    if saving := other.session.document.saving:
        saving.done.wait()
    assert other("get_state")["network"]["unread_runs"] is None


@pytest.mark.parametrize("kind", ["scenarios", "periods"])
def test_runs_with_parts_are_in_the_file(
    small: Any, session: Session, kind: str
) -> None:
    n = session.network
    if kind == "scenarios":
        n.set_scenarios({"low": 0.4, "high": 0.6})
    else:
        n.set_investment_periods([2030, 2040])
    session.mark_changed()
    change = {"type": "Generator", "attribute": "marginal_cost", "change": "multiply"}
    small("run_sensitivity", **change, values=[1, 2], names=["cheap"])
    small.wait_for_run()
    assert len(session.document.runs) == 2
    before = small("get_sensitivity")["results"]
    other = reopen(small)
    assert other("get_sensitivity")["results"] == before


def test_a_report_still_knows_the_runs_of_a_changed_network(swept: Any) -> None:
    key = current_run(swept.session)
    swept("update_components", components=[CHEAPER])
    other = reopen(swept)
    assert other.session.solved is None
    assert current_run(other.session) == key is not None


def test_saving_while_other_runs_wait_keeps_the_last_ones(
    swept: Any, session: Session
) -> None:
    before = session.document.batch
    assert before is not None
    first = session.document
    swept("new_network", template="example")
    swept("optimize")
    with session.lock:
        session.show_network(first)
        swept("run_sensitivity", **LIMIT, values=[14, 13])
        assert session.document.is_queued
        assert swept("get_state")["network"]["runs_to_save"] == 3
        session.save(session.workspace / "runs.nc")
        saving = first.saving
    assert saving is not None
    saving.done.wait()
    other = type(swept)(Session(session.workspace))
    other("load_network", path="runs.nc")
    assert list(other.session.document.runs) == ["15", "10", "6"]
    swept.wait_for_run()
