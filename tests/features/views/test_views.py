from typing import Any

import pytest

from gridduet.core.grid import ActionError


def refuses(call: Any, action: str, *wrong: dict[str, Any]) -> None:
    for arguments in wrong:
        with pytest.raises(ActionError):
            call(action, **arguments)


def test_open_panel_checks_what_it_shows(call: Any) -> None:
    first = call("open_panel", panel="components")
    assert call("open_panel", panel="solver", size="tall")["id"] == first["id"] + 1
    call("open_panel", panel="groups", size="folded")
    refuses(
        call,
        "open_panel",
        {"panel": "map", "size": "tall"},
        {"panel": "groups", "size": "tall"},
        {"panel": "overview"},
        {"panel": "statistics"},
        {"panel": "proposal"},
        {"panel": "kitchen"},
    )
    call("optimize")
    call.wait_for_run()
    call("open_panel", panel="overview")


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
    call("look_at", carriers=["AC"])
    call("look_at", carriers=[])
    refuses(call, "look_at", {"carriers": ["AC", "steam"]})
    storage = {"type": "Composite", "name": "Hamburg storage"}
    call("look_at", components=[storage], open_composites=["Hamburg storage"])
    call("look_at", open_composites="all")
    refuses(
        call,
        "look_at",
        {"open_composites": ["Nope"]},
        {"components": [storage | {"name": "Nope"}]},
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
        "look_at",
        "look_at",
        "look_at",
        "look_at",
        "place_in_schematic",
    ]


def test_the_table_can_be_sorted_by_composite(call: Any) -> None:
    assert call("show_table", type="Store", sort_by="composite")


def test_set_theme_knows_three_looks(call: Any) -> None:
    for theme in ("light", "dark", "system"):
        assert call("set_theme", theme=theme)["arguments"] == {"theme": theme}
    refuses(call, "set_theme", {"theme": "pink"}, {})
