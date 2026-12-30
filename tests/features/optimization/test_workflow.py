"""Several optimizations and power flows that build on each other."""

from typing import Any

import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.results.report.report import current_run

KEEP = {"p_nom": "set"}
EXPAND = {"name": "plan"}
TEST = {"name": "test", "handover": KEEP, "scale": {"Load": {"p_set": 1.5}}}
FLOW = {"name": "flow", "run": "power_flow", "handover": {"p": "set"}}


@pytest.fixture
def small(call: Any) -> Any:
    """Demand is 5 MW in 3 hours. A plant can be built for it, and a dear one exists."""
    call("new_network", hours=3)
    plant = {"bus": "a", "p_nom_extendable": True, "capital_cost": 7}
    call(
        "create_components",
        components=[
            {"type": "Bus", "name": "a", "values": {"v_nom": 110}},
            {"type": "Bus", "name": "b", "values": {"v_nom": 110}},
            {
                "type": "Line",
                "name": "ab",
                "values": {"bus0": "a", "bus1": "b", "x": 10, "r": 1, "s_nom": 50},
            },
            {"type": "Load", "name": "l", "values": {"bus": "b", "p_set": 5}},
            {
                "type": "Generator",
                "name": "new",
                "values": {**plant, "marginal_cost": 1},
            },
            {
                "type": "Generator",
                "name": "old",
                "values": {"bus": "a", "p_nom": 2.5, "marginal_cost": 100},
            },
        ],
    )
    return call


def run(call: Any, *stages: dict[str, Any]) -> dict[str, Any]:
    call("set_workflow", stages=list(stages))
    call("run_workflow")
    call.wait_for_run()
    found = call("get_workflow")["last"]
    return {each["name"]: each for each in found["results"]}


def test_each_stage_builds_on_the_one_before(small: Any, session: Session) -> None:
    found = run(small, EXPAND, TEST, {**FLOW, "scale": {}})
    assert session.run is not None
    assert (session.run.kind, session.run.status) == ("workflow", "solved")
    assert session.run.message == "Workflow: All 3 solved."
    assert found["plan"]["total_cost"] == pytest.approx(5 * 7 + 15)
    # The capacity stays at 5 MW, so that the dear one has to help.
    assert found["test"]["total_cost"] == pytest.approx(5 * 7 + 15 + 2.5 * 3 * 100)
    assert found["test"]["demand"] == pytest.approx(22.5)
    assert found["flow"]["message"] == "Converged in all 3 snapshots."
    assert 22.5 < found["flow"]["generation"] < 22.7
    assert (found["test"]["price"], found["flow"]["price"]) == (100, None)
    # The network has the inputs that it had, and the results of the plain first stage.
    assert session.network.loads.p_set["l"] == 5
    assert session.solved is not None
    assert session.solved.generators.p_nom_opt["new"] == pytest.approx(5)
    log = "\n".join(small("get_solver_log", limit=5000)["lines"])
    assert "=== test ===" in log


def test_stages_are_cases(small: Any) -> None:
    run(small, EXPAND, TEST)
    state = small("get_state")
    assert state["sensitivity"] is None
    assert [each["status"] for each in state["workflow"]["runs"]] == ["solved"] * 2
    assert state["results"]["cases"]["runs"] == ["plan", "test"]
    found = small("get_analysis", metric="total_cost")
    assert found["totals"] == pytest.approx([50, 800])
    small("show_cases", runs=["test"])
    assert small("get_state")["results"]["run"] == "test"
    assert small("get_statistics")["total_cost"] == pytest.approx(800)
    with pytest.raises(ActionError, match="only for a sensitivity"):
        small("show_statistics", metric="total_cost", chart="runs")
    small("duplicate_network", run="test")
    state = small("get_state")
    assert state["network"]["name"].endswith(", test")
    assert state["networks"][-1]["status"] == "solved"
    assert small("get_statistics")["total_cost"] == pytest.approx(800)


def test_a_stage_has_its_own_settings_for_itself_only(
    small: Any, session: Session
) -> None:
    window = {"snapshots": {"last": session.network.snapshots[1].isoformat()}}
    short = {**EXPAND, "options": window}
    found = run(small, short, {**TEST, "name": "all"}, {**FLOW, "after": "plan"})
    assert [found[name]["hours"] for name in ("plan", "all", "flow")] == [2, 3, 2]
    assert found["flow"]["message"] == "Converged in all 2 snapshots."
    # What the network has now is not what the first stage has optimized.
    state = small("get_state")
    assert (state["workflow"]["now"], state["networks"][0]["status"]) == (
        None,
        "unsolved",
    )
    assert state["results"]["run"] == "plan"
    assert small("get_optimization_settings")["changed"] == []


def test_a_stage_has_its_own_constraints_for_itself_only(small: Any) -> None:
    rule = {
        "constraints": {
            "keep_old": {
                "description": "the old one stays on",
                "dims": ["scenario", "generator", "snapshot"],
                "where": "generator == 'old'",
                "expression": "generators_p >= 1",
            }
        }
    }
    strict = {"name": "strict", "overrides": [rule]}
    found = run(small, EXPAND, {**strict, "after": "plan"}, {"name": "free"})
    assert found["strict"]["total_cost"] == pytest.approx(4 * 7 + 12 + 300)
    assert found["free"]["total_cost"] == pytest.approx(50)


def test_a_stage_without_a_solution_stops_those_that_build_on_it(
    small: Any, session: Session
) -> None:
    hard = {**TEST, "name": "hard", "scale": {"Load": {"p_set": 2}}}
    found = run(small, EXPAND, hard, FLOW, {**TEST, "after": "plan"})
    states = {name: each["status"] for name, each in found.items()}
    assert states == {
        "plan": "solved",
        "hard": "failed",
        "flow": "cancelled",
        "test": "solved",
    }
    assert "infeasible" in found["hard"]["message"]
    assert found["flow"]["message"] == "Not run, because 'hard' has no solution."
    assert session.run is not None
    assert session.run.message == "Workflow: 2 of 4 solved, 1 without a solution."


def test_what_does_not_fit_is_refused(small: Any) -> None:
    def refused(match: str, *stages: dict[str, Any]) -> None:
        with pytest.raises(ActionError, match=match):
            small("set_workflow", stages=list(stages))

    refused("receives nothing", TEST)
    refused("There are two stages 'plan'", EXPAND, EXPAND)
    refused("no input 'p_sett'", {**EXPAND, "scale": {"Load": {"p_sett": 2}}})
    refused(
        "Stage 'plan': It has no option solver", EXPAND | {"options": {"solver": 1}}
    )
    refused(
        "There are no snapshots", EXPAND | {"options": {"snapshots": {"first": "2099"}}}
    )
    refused("'x_tol' cannot be 'a'", EXPAND, {**FLOW, "options": {"x_tol": "a"}})
    assert small("get_workflow")["stages"] == []
    with pytest.raises(ActionError, match="no workflow yet"):
        small("run_workflow")


def test_the_recipe_is_kept_and_can_be_written_as_yaml(
    small: Any, session: Session
) -> None:
    first = small("set_workflow", stages=[EXPAND, TEST])
    assert first["starts_from"] == [None, "plan"]
    assert first["stages"] == [EXPAND, TEST]
    text = first["yaml"].replace("1.5", "1.2").replace("name: test", "name: 'more'")
    second = small("set_workflow", yaml=text)
    assert second["stages"][1]["scale"] == {"Load": {"p_set": 1.2}}
    assert small("set_workflow", undo=True)["stages"] == first["stages"]
    with pytest.raises(ActionError, match="no YAML"):
        small("set_workflow", yaml="stages: [")
    with pytest.raises(ActionError, match="run"):
        small("set_workflow", yaml="stages: [{name: a, run: rm}]")
    # Dates are no JSON.
    day = str(session.network.snapshots[0].date())
    text = f"stages: [{{name: a, options: {{snapshots: {{first: {day}}}}}}}]"
    options = small("set_workflow", yaml=text)["stages"][0]["options"]
    assert options == {"snapshots": {"first": day}}

    small("set_workflow", undo=True)
    small("save_network", path="own.nc")
    small("load_network", path="own.nc")
    assert small("get_workflow")["stages"] == first["stages"]
    assert small("set_workflow")["stages"] == []


def test_a_change_makes_the_stages_outdated(small: Any) -> None:
    run(small, EXPAND, TEST)
    small("set_workflow", stages=[EXPAND])
    assert small("get_state")["workflow"]["outdated"]
    small("set_workflow", undo=True)
    assert not small("get_state")["workflow"]["outdated"]
    more = {"type": "Load", "name": "l", "values": {"p_set": 6}}
    small("update_components", components=[more])
    assert small("get_state")["workflow"]["outdated"]


def test_the_recipe_follows_a_rename(small: Any) -> None:
    dear = {"Generator": {"marginal_cost": {"old": 200}}}
    small("set_workflow", stages=[EXPAND, {**TEST, "inputs": dear}])
    new = {"type": "Generator", "name": "old", "new_name": "gas"}
    small("update_components", components=[new])
    found = small("get_workflow")
    assert found["stages"][1]["inputs"] == {
        "Generator": {"marginal_cost": {"gas": 200}}
    }
    assert found["problem"] is None
    old = [{"type": "Generator", "name": "gas"}]
    small.confirm(small("delete_components", components=old))
    assert "gas" in small("get_workflow")["problem"]


def test_a_workflow_that_waits_runs_what_the_network_is_then(
    small: Any, session: Session
) -> None:
    small("set_workflow", stages=[EXPAND, TEST])
    first = session.document
    small("duplicate_network")
    small("run_workflow")
    second = session.document
    small("show_cases", networks=[first.id])
    small("run_workflow")
    state = small("get_state")
    assert state["optimization"]["status"] in {"queued", "running"}
    if state["optimization"]["status"] == "queued":
        assert not state["workflow"]["outdated"]
    small("cancel_optimization")
    assert first.batch is None or not first.batch.solved
    small("show_cases", networks=[second.id])
    small.wait_for_run()
    assert len(second.runs) == 2


def test_a_stage_after_a_power_flow_is_free_again(small: Any) -> None:
    more = {"name": "more", "scale": {"Load": {"p_set": 1.2}}}
    found = run(small, EXPAND, FLOW, more)
    assert found["more"]["status"] == "solved"
    small("show_cases", runs=["flow"])
    assert all(price["price"] is None for price in small("get_statistics")["prices"])


@pytest.mark.parametrize(
    "bad",
    [
        {"overrides": ["/etc/hostname"]},
        {"overrides": 5},
        {"run": ["optimize"]},
        {"inputs": {"Load": {"p_set": {"l": {"a": 1}}}}},
        {"inputs": {"Generator": {"p_nom_max": float("inf")}}},
        "text",
    ],
)
def test_a_recipe_in_a_file_can_be_anything(
    small: Any, session: Session, bad: Any
) -> None:
    stage = {"name": "a", **bad} if isinstance(bad, dict) else bad
    session.note("workflow", {"stages": [stage]})
    assert small("get_workflow")["stages"] == []
    with pytest.raises(ActionError, match="no workflow yet"):
        small("run_workflow")
    small("set_workflow", stages=[EXPAND])


def test_infinity_is_refused(small: Any) -> None:
    text = "stages: [{name: a, inputs: {Generator: {p_nom_max: {new: .inf}}}}]"
    with pytest.raises(ActionError, match="infinite"):
        small("set_workflow", yaml=text)


def test_what_does_not_fit_any_more_is_mended_step_by_step(small: Any) -> None:
    dear = {"Generator": {"marginal_cost": {"old": 200}}}
    broken = {**TEST, "inputs": dear}
    small("set_workflow", stages=[EXPAND, broken, {**broken, "name": "third"}])
    old = [{"type": "Generator", "name": "old"}]
    small.confirm(small("delete_components", components=old))
    left = small("set_workflow", stages=[EXPAND, TEST, {**broken, "name": "third"}])
    assert "old" in left["problem"]
    with pytest.raises(ActionError, match="old"):
        small("run_workflow")
    assert small("set_workflow", stages=[EXPAND, TEST])["problem"] is None


def test_a_report_knows_that_a_stage_was_another_one(
    small: Any, session: Session
) -> None:
    run(small, EXPAND, TEST)
    small("show_cases", runs=["test"])
    before = current_run(session)
    run(small, EXPAND, {**TEST, "scale": {"Load": {"p_set": 1.2}}})
    small("show_cases", runs=["test"])
    assert current_run(session) != before


def test_a_file_has_the_results_of_the_stages(small: Any, session: Session) -> None:
    before = run(small, EXPAND, TEST, FLOW)
    small("show_cases", runs=["test"])
    key = current_run(session)
    small("save_network", path="stages.nc")
    other = type(small)(Session(session.workspace))
    other("load_network", path="stages.nc")
    found = other("get_workflow")["last"]
    assert {each["name"]: each for each in found["results"]} == before
    assert (found["now"], found["is_apart"], found["outdated"]) == (
        "plan",
        False,
        False,
    )
    # A report knows that what it says of a stage is still about the same results.
    other("show_cases", runs=["test"])
    assert current_run(other.session) == key
    other("set_workflow", stages=[EXPAND])
    assert other("get_workflow")["last"]["outdated"]


def test_stages_from_a_file_get_labels_when_they_fit_again(
    small: Any, session: Session
) -> None:
    run(small, EXPAND, TEST)
    small("set_workflow", stages=[EXPAND])
    small("save_network", path="stages.nc")
    other = type(small)(Session(session.workspace))
    other("load_network", path="stages.nc")
    batch = other.session.document.batch
    assert batch is not None
    assert all(one.carried_state_id is None for one in batch.runs)
    other("set_workflow", stages=[EXPAND, TEST])
    with other.session.lock:
        other.session.carry_shapes(other.session.document)
    state_id = other.session.state_id
    assert all(one.carried_state_id == state_id for one in batch.runs)
