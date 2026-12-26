from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

HUB = {"type": "Bus", "name": "Hub", "values": {"x": 9.0, "y": 51.0}}


def test_save_and_load(call: Any, session: Session) -> None:
    call("create_components", components=[HUB])
    call("save_network", path="grids/a.nc")
    assert not session.dirty
    assert call("list_files") == ["grids/a.nc"]

    call("update_components", components=[HUB | {"values": {"x": 1.0}}])
    call.confirm(call("load_network", path="grids/a.nc"))
    assert session.network.buses.at["Hub", "x"] == 9.0
    assert not session.undo_steps



def test_only_the_human_overwrites_the_open_file(call: Any, session: Session) -> None:
    call("save_network", path="other.nc")
    call("save_network", path="mine.nc")
    call("create_components", components=[HUB])
    for arguments in [{}, {"path": "mine.nc"}]:
        assert call("save_network", **arguments) == {"path": "mine.nc"}
    assert not session.dirty

    call.confirm(call("save_network", actor="agent"), approve=False)
    call.confirm(call("save_network", path="other.nc"), approve=False)
    assert session.path == "mine.nc"
    call.confirm(call("save_network", path="other.nc"))
    assert session.path == "other.nc"


@pytest.mark.parametrize("path", ["../a.nc", "/tmp/a.nc", "a.txt"])
def test_files_stay_in_the_workspace(call: Any, path: str) -> None:
    for name in ["save_network", "load_network"]:
        with pytest.raises(ActionError, match=r"workspace|end in"):
            call(name, path=path)
