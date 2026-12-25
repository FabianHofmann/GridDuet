from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError


def refuses(call: Any, action: str, *wrong: dict[str, Any]) -> None:
    for arguments in wrong:
        with pytest.raises(ActionError):
            call(action, **arguments)


def test_open_panel_checks_what_it_shows(call: Any) -> None:
    first = call("open_panel", panel="table")
    assert call("open_panel", panel="solver", size="tall")["id"] == first["id"] + 1
    refuses(
        call,
        "open_panel",
        {"panel": "map", "type": "Line"},
        {"panel": "map", "size": "tall"},
        {"panel": "dispatch"},
        {"panel": "statistics"},
        {"panel": "proposal"},
        {"panel": "kitchen"},
    )
    call("optimize")
    call.wait_for_run()
    call("open_panel", panel="overview", type="Store")
    for type_ in ("Load", "Transformer"):  # One has no table, the other no components.
        with pytest.raises(ActionError, match=type_):
            call("open_panel", panel="overview", type=type_)


def test_views_of_the_inputs_check_what_they_show(call: Any, session: Any) -> None:
    berlin = {"type": "Bus", "name": "Berlin"}
    call("show_table", type="Line", sort_by="s_nom", columns=["length"])
    refuses(call, "show_table", {"type": "Line", "sort_by": "p_nom"})
    series = {"type": "Load", "name": "Berlin load"}
    call("show_time_series", **series, attribute="p_set")
    refuses(
        call,
        "show_time_series",
        series | {"attribute": "bus"},
        series | {"attribute": "nothing"},
        series | {"name": "nobody", "attribute": "p_set"},
    )
    call("look_at", components=[berlin], zoom=2)
    call("look_at")
    session.preview = True
    bremen = {"type": "Bus", "name": "Bremen"}
    call("create_components", actor="agent", components=[bremen | {"values": {}}])
    call("look_at", actor="agent", components=[bremen])
    refuses(
        call,
        "look_at",
        {"components": [{"type": "Bus", "name": "Atlantis"}]},
        {"zoom": 0},
    )
    call("place_in_schematic", bus="Berlin", side="above", beside="Munich")
    refuses(
        call,
        "place_in_schematic",
        {"bus": "Berlin", "side": "above", "beside": "Berlin"},
    )
    assert [r["action"] for r in session.view_requests] == [
        "show_table",
        "show_time_series",
        "look_at",
        "look_at",
        "look_at",
        "place_in_schematic",
    ]
