from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

HUB = {"type": "Bus", "name": "Hub", "values": {"x": 9.0, "y": 51.0}}


def test_undo_returns_to_the_saved_state(call: Any, session: Session) -> None:
    call("save_network", path="a.nc")
    call("create_components", components=[HUB], actor="agent")
    assert session.dirty
    call("undo")
    assert not session.dirty
    assert "Hub" not in call.names("Bus")
    with pytest.raises(ActionError, match="nothing to undo"):
        call("undo")


def test_redo_repeats_what_was_undone(call: Any, session: Session) -> None:
    call("create_components", components=[HUB])
    created = session.state_id
    call("update_components", components=[HUB | {"values": {"x": 10.0}}])
    edited = session.state_id
    call("undo")
    call("undo")
    assert call("get_state")["next_redo"] == "Create Bus 'Hub'"
    call("redo")
    assert session.state_id == created
    call("redo")
    assert session.state_id == edited
    assert session.network.buses.at["Hub", "x"] == 10
    call("undo")
    assert session.network.buses.at["Hub", "x"] == 9


def test_a_new_change_ends_redo(call: Any) -> None:
    call("create_components", components=[HUB])
    call("undo")
    call("create_components", components=[HUB | {"name": "Other"}])
    with pytest.raises(ActionError, match="nothing to redo"):
        call("redo")


def test_an_agent_needs_the_human_to_repeat_a_deletion(call: Any) -> None:
    load = {"type": "Load", "name": "Munich load"}
    call.confirm(call("delete_components", components=[load]))
    call("undo")
    response = call("redo", actor="agent")
    assert "Munich load" in call.names("Load")
    call.confirm(response)
    assert "Munich load" not in call.names("Load")
    call("undo", actor="agent")
    call("redo", actor="human")
    assert "Munich load" not in call.names("Load")

    # What needed no confirmation before needs none now.
    call("create_components", components=[HUB], actor="agent")
    call("undo")
    call("redo", actor="agent")
    assert "Hub" in call.names("Bus")
