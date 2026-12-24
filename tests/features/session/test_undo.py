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
