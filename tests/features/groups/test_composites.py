from pathlib import Path
from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

BATTERY = (Path(__file__).with_name("battery.yaml")).read_text()
BIG = ["big charger", "big discharger"]


@pytest.fixture
def battery(call: Any) -> None:
    call("define_composite", definition=BATTERY)
    values = {"bus": "Berlin", "capital_cost_power": 1, "capital_cost_energy": 1}
    call("edit_composite", type="battery", name="big", values=values)


def info(call: Any, name: str = "battery") -> Any:
    types = {t["name"]: t for t in call("get_groups")["composite_types"]}
    # The example network has this one.
    assert "hydrogen_storage" in types
    return types.get(name)


@pytest.mark.usefixtures("battery")
def test_a_composite_is_added_changed_and_selected(call: Any, session: Session) -> None:
    kinds = {p["name"]: p["kind"] for p in info(call)["parameters"]}
    assert (kinds["bus"], kinds["efficiency"], kinds["max_hours"]) == (
        "bus",
        "number",
        "number",
    )
    values = {"efficiency": 0.8, "max_hours": 2}
    call("edit_composite", type="battery", name="big", values=values)
    (big,) = info(call)["composites"]
    assert (big["values"]["efficiency"], big["values"]["max_hours"]) == (0.8, 2)
    # The parameter goes to both links.
    assert list(session.network.links.efficiency[BIG]) == [0.8, 0.8]
    call("select_group", group="composite", label="big")
    assert len(session.selection) == 4


@pytest.mark.usefixtures("battery")
def test_the_math_of_a_composite_counts(call: Any, session: Session) -> None:
    call("edit_composite", type="battery", name="big", values={"max_hours": 2})
    call("optimize")
    call.wait_for_run()
    n = session.solved
    assert n is not None
    charger, discharger = n.links.p_nom_opt[BIG]
    assert charger > 1
    assert charger == pytest.approx(discharger)
    assert n.stores.e_nom_opt["big store"] <= 2 * charger + 1e-3


@pytest.mark.usefixtures("battery")
def test_a_composite_is_deleted_as_a_whole(call: Any) -> None:
    with pytest.raises(ActionError, match="big"):
        call("remove_group", name="battery")
    part = {"type": "Link", "name": "big charger"}
    response = call("delete_components", components=[part])
    assert "big store" in response["reason"]
    call.confirm(response)
    assert "big dc" not in call.names("Bus")
    assert info(call)["composites"] == []
    call("remove_group", name="battery")
    assert info(call) is None


@pytest.mark.usefixtures("battery")
def test_wrong_composites(call: Any, session: Session) -> None:
    before = len(session.network.links)
    for values in [{"bus": "nowhere"}, {}, {"bus": "Berlin", "size": 1}]:
        with pytest.raises(ActionError):
            call("edit_composite", type="battery", name="new", values=values)
    assert len(session.network.links) == before


@pytest.mark.parametrize(
    "text", ["/etc/passwd", "a: [", "name: x\ncomponents: {Nothing: {a: {}}}"]
)
def test_wrong_definitions(call: Any, text: str) -> None:
    with pytest.raises(ActionError):
        call("define_composite", definition=text)


def test_the_human_sees_proposed_composites(call: Any, session: Session) -> None:
    session.preview = True
    call("define_composite", actor="agent", definition=BATTERY)
    values = {"bus": "Berlin"}
    call("edit_composite", actor="agent", type="battery", name="b", values=values)
    assert session.proposal
    shown = session.proposal.info()
    assert shown["parts"] == ["New composite type battery"]
    assert shown["counts"]["added"] == 4


@pytest.mark.usefixtures("battery")
def test_a_type_is_replaced_only_on_purpose(call: Any, session: Session) -> None:
    with pytest.raises(ActionError, match="already"):
        call("define_composite", definition=BATTERY)
    other = BATTERY.replace("components:", "components:\n  Generator: {}")
    call("define_composite", definition=other, replace=True)
    assert info(call)["composites"][0]["name"] == "big"
    session.preview = True
    values = {"bus": "Munich"}
    call("edit_composite", actor="agent", type="battery", name="b", values=values)
    assert session.proposal
    assert session.proposal.info()["parts"] == []


def test_parameters_of_further_ports(call: Any) -> None:
    text = """
name: chp
parameters: {gas: null, power: null, heat: null, eta_heat: null}
components:
  Link:
    plant: {bus0: $gas, bus1: $power, bus2: $heat, efficiency2: $eta_heat}
"""
    call("define_composite", definition=text)
    values = {"gas": "Berlin", "power": "Munich", "heat": "Cologne", "eta_heat": 0.5}
    call("edit_composite", type="chp", name="one", values=values)
    assert info(call, "chp")["composites"][0]["values"]["eta_heat"] == 0.5


def test_the_example_shows_how_a_composite_works(call: Any, session: Session) -> None:
    found = info(call, "hydrogen_storage")
    parts = {part["name"]: part for part in found["parts"]}
    assert parts["electrolyser"] == {
        "name": "electrolyser",
        "type": "Link",
        "buses": {"bus0": "$bus", "bus1": "@h2"},
    }
    assert [rule["kind"] for rule in found["math"]] == ["constraint"]
    (storage,) = found["composites"]
    assert {m["part"]: m["type"] for m in storage["members"]} == {
        "h2": "Bus",
        "electrolyser": "Link",
        "fuel_cell": "Link",
        "tank": "Store",
    }
    call("optimize")
    call.wait_for_run()
    n = session.solved
    assert n is not None
    # It is worth its cost, and its constraint makes a difference.
    fuel_cell = n.links.p_nom_opt["Hamburg storage fuel_cell"]
    assert fuel_cell > 1
    tank = n.stores.e_nom_opt["Hamburg storage tank"]
    assert tank == pytest.approx(20 * fuel_cell)


def test_the_agent_can_define_what_the_example_shows(call: Any) -> None:
    example = call("get_groups")["composite_example"]
    call("define_composite", actor="agent", definition=example)
    values = {"bus": "Berlin"}
    call("edit_composite", actor="agent", type="battery", name="b", values=values)
    call("optimize", actor="agent")
    call.wait_for_run()
    assert call.session.run.status == "solved"


def test_the_buses_of_a_composite_are_where_it_is(call: Any, session: Session) -> None:
    def place(bus: str) -> list[float]:
        return list(session.network.buses.loc[bus, ["x", "y"]])

    call("define_composite", definition=BATTERY)
    arguments = {"type": "battery", "name": "big"}
    call("edit_composite", **arguments, values={"bus": "Berlin"})
    assert place("big dc") == place("Berlin")
    call("edit_composite", **arguments, values={"bus": "Munich"})
    assert place("big dc") == place("Munich")
    # A place of its own stays.
    moved = {"type": "Bus", "name": "big dc", "values": {"x": 1.0, "y": 2.0}}
    call("update_components", components=[moved])
    call("edit_composite", **arguments, values={"bus": "Cologne"})
    assert place("big dc") == [1, 2]


def test_a_composite_keeps_its_place_with_scenarios(
    call: Any, session: Session
) -> None:
    call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    values = {"bus": "Munich"}
    call(
        "edit_composite", type="hydrogen_storage", name="Hamburg storage", values=values
    )
    buses = session.network.buses.xs("Hamburg storage h2", level="name")
    assert set(buses.x) == {11.58}
    assert len(info(call, "hydrogen_storage")["composites"]) == 1


def test_a_long_list_of_composites_is_cut(call: Any) -> None:
    call("edit_composite", type="hydrogen_storage", name="b", values={"bus": "Berlin"})
    (found,) = call("get_groups", limit=1)["composite_types"]
    assert (found["total"], len(found["composites"])) == (2, 1)
