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

    call.confirm(call("save_network"), approve=False)
    call.confirm(call("save_network"))


@pytest.mark.parametrize("path", ["../a.nc", "/tmp/a.nc", "a.txt"])
def test_files_stay_in_the_workspace(call: Any, path: str) -> None:
    for name in ["save_network", "load_network"]:
        with pytest.raises(ActionError, match=r"workspace|end in"):
            call(name, path=path)
