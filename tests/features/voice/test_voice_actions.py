from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError


def test_the_human_confirms_the_microphone(call: Any, session: Any) -> None:
    waiting = call("set_voice", actor="agent", listening=True)
    assert "microphone" in waiting["reason"]
    assert not session.view_requests
    request = call.confirm(waiting)
    assert request["arguments"]["listening"] is True
    call("set_voice", actor="agent", listening=False, voice="M2", speed=1.2)
    assert session.view_requests[-1]["arguments"] == {
        "listening": False,
        "download": None,
        "read_aloud": None,
        "voice": "M2",
        "speed": 1.2,
        "interrupt": None,
    }
    waiting = call("set_voice", actor="agent", download=True)
    assert "618 MB" in waiting["reason"]
    assert call.confirm(waiting)["arguments"]["download"] is True
    with pytest.raises(ActionError):
        call("set_voice", speed=9)
