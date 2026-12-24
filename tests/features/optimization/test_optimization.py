from typing import Any

import pypsa
import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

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
