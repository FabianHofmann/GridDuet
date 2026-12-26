import time
from pathlib import Path
from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.runs import RunProcess, StepPlan
from pypsa_gui.core.session import Session


def test_steps_keep_their_own_status_and_result(call: Any, session: Session) -> None:
    session.start_run([StepPlan("optimize", "First"), StepPlan("optimize", "Second")])
    call.wait_for_run()
    assert session.run is not None
    assert session.run.status == "solved", session.run.message
    assert [(s.name, s.status) for s in session.run.steps] == [
        ("First", "solved"),
        ("Second", "solved"),
    ]
    objective = call("get_results")["objective"]
    assert call("get_results", step="First")["objective"] == pytest.approx(objective)
    with pytest.raises(ActionError, match="no results of a step"):
        call("get_results", step="Third")


def test_a_failed_step_stops_the_run_and_keeps_earlier_results(
    call: Any, session: Session
) -> None:
    session.start_run(
        [
            StepPlan("optimize", "First"),
            StepPlan("missing", "Second"),
            StepPlan("optimize", "Third"),
        ]
    )
    call.wait_for_run()
    assert session.run is not None
    assert session.run.status == "failed"
    assert "missing" in session.run.message
    assert [s.status for s in session.run.steps] == ["solved", "failed", "waiting"]
    assert call("get_results", step="First")["objective"] > 0


def test_a_stopped_run_leaves_no_files(call: Any, session: Session) -> None:
    call("optimize")
    process = session.document.process
    assert process is not None
    folder: Path = process.folder
    call("new_network")
    assert process.folder.exists()
    call.confirm(call("close_network", network=session.documents[0].id))
    deadline = time.monotonic() + 10
    while folder.exists():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_unreadable_events_end_the_run(
    call: Any, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: RunProcess) -> Any:
        raise ValueError("not JSON")

    monkeypatch.setattr(RunProcess, "events", broken)
    call("optimize")
    call.wait_for_run()
    assert session.run is not None
    assert session.run.status == "failed"
    assert "not JSON" in session.run.message
