from typing import Any

import numpy as np
import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.parts import copy_network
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


def test_undo_keeps_time_series_only_once(call: Any, session: Session) -> None:
    series = session.network.loads_t.p_set
    assert not series.empty
    call("create_components", components=[HUB])
    kept = session.undo_steps[-1].network.loads_t.p_set
    now = session.network.loads_t.p_set
    for name in series:
        assert np.shares_memory(kept[name].array, now[name].array)


def test_undo_brings_time_series_back(call: Any, session: Session) -> None:
    before = session.network.loads_t.p_set.copy()
    change = {"type": "Load", "attribute": "p_set", "change": "multiply", "value": 2}
    call("change_many", **change)
    after = session.network.loads_t.p_set.copy()
    assert after.equals(before * 2)
    call("undo")
    assert session.network.loads_t.p_set.equals(before)
    call("redo")
    assert session.network.loads_t.p_set.equals(after)


def test_a_write_in_place_stays_in_one_copy(session: Session) -> None:
    n = session.network
    before = n.loads_t.p_set.copy()
    other = copy_network(n)
    other.loads_t.p_set.iloc[0, 0] = -1.0
    other.loads_t.p_set *= 2
    other.loads_t.p_set["new"] = 1.0
    assert n.loads_t.p_set.equals(before)
    n.loads_t.p_set.iloc[1, 0] = -5.0
    assert other.loads_t.p_set.iloc[1, 0] == before.iloc[1, 0] * 2
