from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError


def test_open_panel_checks_what_it_shows(call: Any) -> None:
    first = call("open_panel", panel="table", type="Line")
    assert call("open_panel", panel="map")["id"] == first["id"] + 1
    for wrong in (
        {"panel": "map", "type": "Line"},
        {"panel": "table", "bus": "Berlin"},
        {"panel": "dispatch"},
        {"panel": "map", "snapshot": 1},
        {"panel": "statistics"},
        {"panel": "kitchen"},
    ):
        with pytest.raises(ActionError):
            call("open_panel", **wrong)
    call("optimize")
    call.wait_for_run()
    call("open_panel", panel="dispatch", bus="Berlin", snapshot=23)
    with pytest.raises(ActionError, match="only 24 snapshots"):
        call("open_panel", panel="dispatch", snapshot=24)
    call("open_panel", panel="overview", type="Store")
    for type_ in ("Load", "Link"):  # One has no table, the other no components.
        with pytest.raises(ActionError, match=type_):
            call("open_panel", panel="overview", type=type_)
    with pytest.raises(ActionError, match="Atlantis"):
        call("open_panel", panel="dispatch", bus="Atlantis")
