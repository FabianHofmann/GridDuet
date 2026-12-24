from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

HUB = {"type": "Bus", "name": "Hub", "values": {"x": 9.0, "y": 51.0}}
AT_HAMBURG = {"bus": "Hamburg"}
NEW_LINE = {"bus0": "Hamburg", "bus1": "Munich", "x": 100, "s_nom": 500}


@pytest.mark.parametrize(
    ("type_", "values", "change"),
    [
        ("Bus", {"x": 9.0, "y": 51.0}, {"v_nom": 220.0}),
        ("Line", NEW_LINE, {"s_nom": 900.0}),
        ("Generator", AT_HAMBURG, {"p_nom": 100.0, "p_nom_extendable": True}),
        ("Load", AT_HAMBURG, {"p_set": 50.0}),
        ("Store", AT_HAMBURG, {"e_nom": 10.0}),
    ],
)
def test_create_edit_rename_delete(
    call: Any, session: Session, type_: str, values: dict, change: dict
) -> None:
    ref = {"type": type_, "name": "new"}
    call("create_components", components=[ref | {"values": values}])
    call("select", components=[ref])
    call(
        "update_components",
        components=[ref | {"values": change, "new_name": "renamed"}],
    )
    item = call("get_components", type=type_, names=["renamed"])["items"][0]
    assert item["values"].items() >= change.items()
    assert session.selection == [{"type": type_, "name": "renamed"}]

    response = call("delete_components", components=[ref | {"name": "renamed"}])
    assert "renamed" in call.names(type_)
    call.confirm(response)
    assert "renamed" not in call.names(type_)
    assert session.selection == []


@pytest.mark.parametrize(
    ("component", "message"),
    [
        ({"type": "Bus", "name": "Berlin"}, "already exists"),
        ({"type": "Bus", "name": " "}, "needs a name"),
        ({"type": "Load", "name": "l"}, "does not exist"),
        ({"type": "Load", "name": "l", "values": {"bus": "?"}}, "does not exist"),
        ({"type": "Bus", "name": "b", "values": {"volt": 1}}, "no input attribute"),
        ({"type": "Bus", "name": "b", "values": {"v_nom": "x"}}, "needs a number"),
        ({"type": "Bus", "name": "b", "values": {"v_nom": [1]}}, "time series"),
        (
            {
                "type": "Line",
                "name": "l",
                "values": {"bus0": "Berlin", "bus1": "Berlin"},
            },
            "two different buses",
        ),
        (
            {"type": "Load", "name": "l", "values": AT_HAMBURG | {"p_set": [1, 2]}},
            "needs 24 values",
        ),
        ({"type": "Link", "name": "l"}, "Input should be"),
    ],
)
def test_invalid_input_changes_nothing(
    call: Any, session: Session, component: dict, message: str
) -> None:
    before = session.state_id
    with pytest.raises(ActionError, match=message):
        call("create_components", components=[HUB, component])
    assert "Hub" not in call.names("Bus")
    assert session.state_id == before
    assert not session.undo_steps


def test_rename_refuses_a_taken_name(call: Any, session: Session) -> None:
    ref = {"type": "Load", "name": "Berlin load", "new_name": "Munich gas"}
    with pytest.raises(ActionError):
        call("update_components", components=[ref])
    assert "Berlin load" in call.names("Load")


def test_time_series_and_constant_replace_each_other(call: Any) -> None:
    ref = {"type": "Load", "name": "Berlin load"}
    profile = [float(i) for i in range(24)]

    def read() -> dict:
        query = {"type": "Load", "names": ["Berlin load"], "include_series": True}
        return call("get_components", **query)["items"][0]

    call("update_components", components=[ref | {"values": {"p_set": profile}}])
    assert read()["series"]["p_set"] == profile
    call("update_components", components=[ref | {"values": {"p_set": 7}}])
    assert "series" not in read()
    assert read()["values"]["p_set"] == 7


def test_deleting_a_bus_names_and_removes_what_is_attached(
    call: Any, session: Session
) -> None:
    session.network.add("Link", "cable", bus0="Hamburg", bus1="Munich")
    response = call(
        "delete_components", components=[{"type": "Bus", "name": "Hamburg"}]
    )
    for name in ["Hamburg-Berlin", "Hamburg load", "Hamburg wind", "cable"]:
        assert name in response["reason"]
    call.confirm(response)
    assert "Hamburg-Berlin" not in call.names("Line")
    assert session.network.links.empty
    call("undo")
    assert "Hamburg-Berlin" in call.names("Line")
