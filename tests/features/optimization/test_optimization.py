import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import highspy
import pypsa
import pytest

from gridduet.core import session as session_module
from gridduet.core.grid import ActionError
from gridduet.core.runs import RunProcess, StepPlan
from gridduet.core.session import Session
from gridduet.features.optimization.options import OPTIONS

HUB = {"type": "Bus", "name": "Hub", "values": {"x": 9.0, "y": 51.0}}


def test_optimize_edit_save_and_reload(call: Any, session: Session) -> None:
    with pytest.raises(ActionError, match="no results"):
        call("get_results")
    assert call("optimize", actor="agent")["status"] == "running"
    with pytest.raises(ActionError, match="running already"):
        call("optimize")
    call.wait_for_run()
    assert session.run is not None
    assert session.run.status == "solved", session.run.message

    results = call("get_results")
    generators = next(t for t in results["tables"] if t["type"] == "Generator")
    supply = sum(g["energy"] for g in generators["rows"])
    demand = session.network.loads_t.p_set.sum().sum()
    assert supply >= demand
    assert not results["outdated"]
    assert (
        len(call("get_results", type="Line", name="Hamburg-Berlin")["snapshots"]) == 24
    )

    call("save_network", path="solved.nc")
    call("create_components", components=[HUB])
    assert call("get_results")["outdated"]
    call("undo")
    assert not call("get_results")["outdated"]

    call("load_network", path="solved.nc")
    assert call("get_results")["objective"] == pytest.approx(results["objective"])
    call("create_components", components=[HUB])
    call("save_network", path="edited.nc")
    assert not pypsa.Network(session.workspace / "edited.nc").is_solved


def test_infeasible_problem_is_reported(call: Any, session: Session) -> None:
    load = {"type": "Load", "name": "Berlin load", "values": {"p_set": 1e6}}
    call("update_components", components=[load])
    call("optimize")
    call.wait_for_run()
    assert session.run is not None
    assert session.run.status == "failed"
    assert "infeasible" in session.run.message.lower()


def test_solver_settings_reach_the_solver(call: Any, session: Session) -> None:
    assert "highs" in call("get_optimization_settings")["solvers"]
    session.network.generators["committable"] = True
    call("optimize", options={"threads": 1, "mip_rel_gap": 0.25})
    call.wait_for_run()
    assert session.run and session.run.status == "solved", session.run
    log = "\n".join(call("get_solver_log", limit=1000)["lines"])
    assert "tolerance: 25%" in log
    assert "integer variables" in log

    call("set_optimization_settings", linearized_unit_commitment=True)
    call("optimize")
    call.wait_for_run()
    assert "integer variables" not in "\n".join(
        call("get_solver_log", limit=1000)["lines"]
    )
    # Without units that are on or off, there are prices.
    assert call("get_dispatch")["mean_price"] > 0

    with pytest.raises(ActionError, match="not installed"):
        call("optimize", solver="abacus")


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"problem_fn": "FILE", "io_api": "lp"}, "'problem_fn' is not supported"),
        ({"solution_fn": "FILE"}, "not supported"),
        ({"log_file": "FILE"}, "not supported"),
        ({"solution_file": "FILE"}, "not supported"),
        ({"mock_solve": True}, "not supported"),
        ({"presolv": "off"}, "Supported are time_limit"),
        ({"presolve": "FILE"}, "must be one of off, choose, on"),
        ({"threads": 1.5}, "whole number"),
        ({"time_limit": "60; rm"}, "needs a number"),
    ],
)
def test_options_cannot_reach_files_or_be_misspelt(
    call: Any, session: Session, tmp_path: Path, options: dict[str, Any], message: str
) -> None:
    file = tmp_path / "mine.txt"
    file.write_text("mine")
    options = {k: str(file) if v == "FILE" else v for k, v in options.items()}
    with pytest.raises(ActionError, match=message):
        call("optimize", options=options, actor="agent")
    assert session.run is None
    assert file.read_text() == "mine"


def test_the_listed_options_exist_in_highs() -> None:
    solver = highspy.Highs()
    for name in OPTIONS["highs"]:
        status, _ = solver.getOptionType(name)
        assert status == highspy.HighsStatus.kOk, name


def test_a_time_limit_without_a_solution_is_explained(
    call: Any, session: Session
) -> None:
    session.network.generators["committable"] = True
    call("optimize", options={"time_limit": 1e-5})
    call.wait_for_run()
    assert session.run and session.run.status == "failed"
    assert "without a solution" in session.run.message


def test_cancel_keeps_the_results_before(call: Any, session: Session) -> None:
    with pytest.raises(ActionError, match="No optimization"):
        call("cancel_optimization")
    call("optimize")
    call.wait_for_run()
    before = call("get_state")["results"]
    call("optimize")
    call("cancel_optimization")
    assert session.run and session.run.status == "cancelled"
    assert session.run.steps[0].status in {"waiting", "cancelled"}
    assert call("get_state")["results"] == before
    # A new run can start at once.
    call("optimize")
    call.wait_for_run()
    assert session.run.status == "solved"


def test_cancel_ends_programs_that_a_solver_started(
    session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A worker that starts another program, like the solvers CBC and GLPK.
    fake = tmp_path / "worker.sh"
    pid = tmp_path / "pid"
    fake.write_text(f"#!/bin/sh\nsleep 60 &\necho $! > {pid}\nwait\n")
    fake.chmod(0o755)
    monkeypatch.setattr(sys, "executable", str(fake))
    process = RunProcess(session.network, [StepPlan("optimize", "Optimization")])
    process.start()
    deadline = time.monotonic() + 10
    while not (pid.exists() and pid.read_text().strip()):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    process.kill()
    state = ["ps", "-o", "stat=", "-p", pid.read_text().strip()]
    while subprocess.run(state, capture_output=True, text=True).stdout.strip("Z+ \n"):
        assert time.monotonic() < deadline, "The program still runs."
        time.sleep(0.02)
    process.clean_up()


def test_an_empty_network_is_refused_in_plain_words(call: Any) -> None:
    call("new_network")
    with pytest.raises(ActionError, match="no buses yet"):
        call("optimize")
    at = {"bus": "b"}
    components = [
        {"type": "Bus", "name": "b"},
        {"type": "Load", "name": "l", "values": {**at, "p_set": 1}},
        {"type": "Generator", "name": "g", "values": {**at, "p_nom": 2}},
    ]
    call("create_components", components=components)
    call("optimize")
    call.wait_for_run()
    assert call.session.run.status == "failed"
    assert "Nothing in the network has a cost yet" in call.session.run.message


def test_a_run_waits_for_that_of_another_network(call: Any, session: Session) -> None:
    first = call("get_state")["network"]["id"]
    second = call("duplicate_network", name="Second")["id"]
    third = call("duplicate_network", name="Third")["id"]
    call("show_cases", networks=[first])
    assert call("optimize")["status"] == "running"
    waiting = {}
    for id_ in (second, third):
        call("show_cases", networks=[id_])
        waiting[id_] = call("optimize")
        with pytest.raises(ActionError, match="running already"):
            call("optimize")
    assert "1 more before it" in waiting[third]["message"]
    assert waiting[second]["status"] == "queued"
    assert "Six German cities" in waiting[second]["message"]
    states = {each["id"]: each["status"] for each in call("get_state")["networks"]}
    assert [states[id_] for id_ in (second, third)] == ["queued", "queued"]
    # What is changed until then counts.
    call("change_many", type="Load", attribute="p_set", change="multiply", value=0.5)
    call("show_cases", networks=[second])
    call("cancel_optimization")
    assert session.run and session.run.status == "cancelled"

    call("show_cases", networks=[third])
    assert session.run and "1 more" not in session.run.message
    call.wait_for_run()
    assert session.run and session.run.status == "solved"
    assert not call("get_state")["results"]["outdated"]
    by_id = {document.id: document for document in session.documents}
    assert by_id[first].status == "solved" and by_id[second].solved is None


def test_the_next_run_starts_when_a_network_is_closed(call: Any) -> None:
    first = call("get_state")["network"]["id"]
    call("optimize")
    call("duplicate_network")
    assert call("optimize")["status"] == "queued"
    call.confirm(call("close_network", network=first))
    call.wait_for_run()
    assert call.session.run.status == "solved"


def test_a_run_that_cannot_start_lets_the_next_one_start(
    call: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def start(network: Any, plan: Any) -> Any:
        if network.name == "Large":
            raise MemoryError("too large")
        return RunProcess(network, plan)

    monkeypatch.setattr(session_module, "RunProcess", start)
    call("optimize")
    large = call("duplicate_network", name="Large")["id"]
    call.session.document.solver_log = "of the run before"
    call("optimize")
    call("duplicate_network", name="Small")
    call("optimize")
    call.wait_for_run()
    assert call.session.run.status == "solved"
    failed = next(d for d in call.session.documents if d.id == large)
    assert failed.run.status == "failed" and "too large" in failed.run.message
    assert failed.solver_log == ""


def test_nothing_starts_once_the_app_stops(call: Any) -> None:
    call("optimize")
    call("duplicate_network")
    call("optimize")
    call.session.stop_runs()
    call("show_cases", networks=[call.session.documents[0].id])
    call.wait_for_run()
    assert not any(d.is_running for d in call.session.documents)
