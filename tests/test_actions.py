import time
from typing import Any

import pypsa
import pytest

from pypsa_gui.grid import LIST_NAMES, ActionError
from pypsa_gui.registry import ACTIONS
from pypsa_gui.session import Session

HUB = {"type": "Bus", "name": "Hub", "values": {"x": 9.0, "y": 51.0}}
AT_HAMBURG = {"bus": "Hamburg"}
NEW_LINE = {"bus0": "Hamburg", "bus1": "Munich", "x": 100, "s_nom": 500}


def names(session: Session, type_: Any) -> set[str]:
    return set(session.network.c[LIST_NAMES[type_]].static.index)


def wait_for_run(session: Session) -> None:
    deadline = time.monotonic() + 60
    while session.run and session.run.status == "running":
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_the_tool_set_stays_small() -> None:
    assert len(ACTIONS) == 14
    assert all(a.description for a in ACTIONS.values())


@pytest.mark.parametrize(
    ("type_", "values", "change"),
    [
        ("Bus", {"x": 9.0, "y": 51.0}, {"v_nom": 220.0}),
        ("Line", NEW_LINE, {"s_nom": 900.0}),
        ("Generator", AT_HAMBURG, {"p_nom": 100.0, "p_nom_extendable": True}),
        ("Load", AT_HAMBURG, {"p_set": 50.0}),
        ("Store", AT_HAMBURG, {"e_nom": 10.0}),
    ],
)
def test_create_edit_rename_delete(
    call: Any, session: Session, type_: str, values: dict, change: dict
) -> None:
    ref = {"type": type_, "name": "new"}
    call("create_components", components=[ref | {"values": values}])
    call("select", components=[ref])
    call(
        "update_components",
        components=[ref | {"values": change, "new_name": "renamed"}],
    )
    item = call("get_components", type=type_, names=["renamed"])["items"][0]
    assert item["values"].items() >= change.items()
    assert session.selection == [{"type": type_, "name": "renamed"}]

    response = call("delete_components", components=[ref | {"name": "renamed"}])
    assert "renamed" in names(session, type_)
    call.confirm(response)
    assert "renamed" not in names(session, type_)
    assert session.selection == []


@pytest.mark.parametrize(
    ("component", "message"),
    [
        ({"type": "Bus", "name": "Berlin"}, "already exists"),
        ({"type": "Bus", "name": " "}, "needs a name"),
        ({"type": "Load", "name": "l"}, "does not exist"),
        ({"type": "Load", "name": "l", "values": {"bus": "?"}}, "does not exist"),
        ({"type": "Bus", "name": "b", "values": {"volt": 1}}, "no input attribute"),
        ({"type": "Bus", "name": "b", "values": {"v_nom": "x"}}, "needs a number"),
        ({"type": "Bus", "name": "b", "values": {"v_nom": [1]}}, "time series"),
        (
            {
                "type": "Line",
                "name": "l",
                "values": {"bus0": "Berlin", "bus1": "Berlin"},
            },
            "two different buses",
        ),
        (
            {"type": "Load", "name": "l", "values": AT_HAMBURG | {"p_set": [1, 2]}},
            "needs 24 values",
        ),
        ({"type": "Link", "name": "l"}, "Input should be"),
    ],
)
def test_invalid_input_changes_nothing(
    call: Any, session: Session, component: dict, message: str
) -> None:
    before = session.state_id
    with pytest.raises(ActionError, match=message):
        call("create_components", components=[HUB, component])
    assert "Hub" not in names(session, "Bus")
    assert session.state_id == before
    assert not session.undo_steps


def test_failed_edit_keeps_the_selection(call: Any, session: Session) -> None:
    ref = {"type": "Bus", "name": "Berlin"}
    call("select", components=[ref])
    bad = {"type": "Bus", "name": "nowhere"}
    with pytest.raises(ActionError):
        call("update_components", components=[ref | {"new_name": "Bonn"}, bad])
    assert session.selection == [ref]


def test_rename_refuses_a_taken_name(call: Any, session: Session) -> None:
    ref = {"type": "Load", "name": "Berlin load", "new_name": "Munich gas"}
    with pytest.raises(ActionError):
        call("update_components", components=[ref])
    assert "Berlin load" in names(session, "Load")


def test_time_series_and_constant_replace_each_other(call: Any) -> None:
    ref = {"type": "Load", "name": "Berlin load"}
    profile = [float(i) for i in range(24)]

    def read() -> dict:
        query = {"type": "Load", "names": ["Berlin load"], "include_series": True}
        return call("get_components", **query)["items"][0]

    call("update_components", components=[ref | {"values": {"p_set": profile}}])
    assert read()["series"]["p_set"] == profile
    call("update_components", components=[ref | {"values": {"p_set": 7}}])
    assert "series" not in read()
    assert read()["values"]["p_set"] == 7


def test_deleting_a_bus_names_and_removes_what_is_attached(
    call: Any, session: Session
) -> None:
    session.network.add("Link", "cable", bus0="Hamburg", bus1="Munich")
    response = call(
        "delete_components", components=[{"type": "Bus", "name": "Hamburg"}]
    )
    for name in ["Hamburg-Berlin", "Hamburg load", "Hamburg wind", "cable"]:
        assert name in response["reason"]
    call.confirm(response)
    assert "Hamburg-Berlin" not in names(session, "Line")
    assert session.network.links.empty
    call("undo")
    assert "Hamburg-Berlin" in names(session, "Line")


def test_denied_request_changes_nothing(call: Any, session: Session) -> None:
    ref = {"type": "Load", "name": "Berlin load"}
    response = call("delete_components", actor="agent", components=[ref])
    call.confirm(response, approve=False)
    assert "Berlin load" in names(session, "Load")
    assert not session.pending
    assert [e.outcome for e in session.log] == ["waiting", "denied"]


def test_confirmation_covers_only_what_the_human_read(
    call: Any, session: Session
) -> None:
    response = call("delete_components", components=[{"type": "Bus", "name": "Berlin"}])
    late = {"type": "Load", "name": "late", "values": {"bus": "Berlin"}}
    call("create_components", components=[late], actor="agent")
    with pytest.raises(ActionError, match="Read the request again"):
        call.confirm(response)
    assert "Berlin" in names(session, "Bus")
    assert "late" in session.pending[response["confirmation_id"]].reason
    call.confirm(response)
    assert "Berlin" not in names(session, "Bus")


def test_repeated_request_asks_once(call: Any, session: Session) -> None:
    ref = {"type": "Load", "name": "Berlin load"}
    first = call("delete_components", components=[ref])
    assert call("delete_components", components=[ref]) == first
    assert len(session.pending) == 1


def test_save_and_load(call: Any, session: Session) -> None:
    call("create_components", components=[HUB])
    call("save_network", path="grids/a.nc")
    assert not session.dirty
    assert call("list_files") == ["grids/a.nc"]

    call("update_components", components=[HUB | {"values": {"x": 1.0}}])
    call.confirm(call("load_network", path="grids/a.nc"))
    assert session.network.buses.at["Hub", "x"] == 9.0
    assert not session.undo_steps

    call.confirm(call("save_network"), approve=False)
    call.confirm(call("save_network"))


@pytest.mark.parametrize("path", ["../a.nc", "/tmp/a.nc", "a.txt"])
def test_files_stay_in_the_workspace(call: Any, path: str) -> None:
    for name in ["save_network", "load_network"]:
        with pytest.raises(ActionError, match=r"workspace|end in"):
            call(name, path=path)


def test_undo_returns_to_the_saved_state(call: Any, session: Session) -> None:
    call("save_network", path="a.nc")
    call("create_components", components=[HUB], actor="agent")
    assert session.dirty
    call("undo")
    assert not session.dirty
    assert "Hub" not in names(session, "Bus")
    with pytest.raises(ActionError, match="nothing to undo"):
        call("undo")


def test_log_says_who_what_when(call: Any, session: Session) -> None:
    call("create_components", components=[HUB], actor="agent")
    call("get_state")
    (entry,) = session.log
    assert (entry.actor, entry.summary) == ("agent", "Create Bus 'Hub'")
    assert entry.time


def test_optimize_edit_save_and_reload(call: Any, session: Session) -> None:
    with pytest.raises(ActionError, match="no results"):
        call("get_results")
    assert call("optimize", actor="agent")["status"] == "running"
    with pytest.raises(ActionError, match="running already"):
        call("optimize")
    wait_for_run(session)
    assert session.run is not None
    assert session.run.status == "solved", session.run.message

    results = call("get_results")
    supply = sum(g["energy_mwh"] for g in results["generators"])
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
    wait_for_run(session)
    assert session.run is not None
    assert session.run.status == "failed"
    assert "infeasible" in session.run.message.lower()
