from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.registry import ACTIONS
from pypsa_gui.core.session import Session

HUB = {"type": "Bus", "name": "Hub", "values": {"x": 9.0, "y": 51.0}}


def test_the_tool_set_stays_small() -> None:
    # A new control needs an equivalent for the agent, but often an argument is enough.
    assert len(ACTIONS) <= 50
    assert all(a.description for a in ACTIONS.values())


def test_failed_edit_keeps_the_selection(call: Any, session: Session) -> None:
    ref = {"type": "Bus", "name": "Berlin"}
    call("select", components=[ref])
    bad = {"type": "Bus", "name": "nowhere"}
    with pytest.raises(ActionError):
        call("update_components", components=[ref | {"new_name": "Bonn"}, bad])
    assert session.selection == [ref]


def test_denied_request_changes_nothing(call: Any, session: Session) -> None:
    ref = {"type": "Load", "name": "Berlin load"}
    response = call("delete_components", actor="agent", components=[ref])
    call.confirm(response, approve=False)
    assert "Berlin load" in call.names("Load")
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
    assert "Berlin" in call.names("Bus")
    assert "late" in session.pending[response["confirmation_id"]].reason
    call.confirm(response)
    assert "Berlin" not in call.names("Bus")


def test_repeated_request_asks_once(call: Any, session: Session) -> None:
    ref = {"type": "Load", "name": "Berlin load"}
    first = call("delete_components", components=[ref])
    assert call("delete_components", components=[ref]) == first
    assert len(session.pending) == 1


def test_log_says_who_what_when(call: Any, session: Session) -> None:
    call("create_components", components=[HUB], actor="agent")
    call("get_state")
    (entry,) = session.log
    assert (entry.actor, entry.summary) == ("agent", "Create Bus 'Hub'")
    assert entry.time
