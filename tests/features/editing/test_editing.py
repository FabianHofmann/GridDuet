import time
from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session

HUB = {"type": "Bus", "name": "Hub", "values": {"x": 9.0, "y": 51.0}}
AT_HAMBURG = {"bus": "Hamburg"}
TWO_BUSES = {"bus0": "Hamburg", "bus1": "Munich"}
NEW_LINE = TWO_BUSES | {"x": 100, "s_nom": 500}


@pytest.mark.parametrize(
    ("type_", "values", "change"),
    [
        ("Bus", {"x": 9.0, "y": 51.0}, {"v_nom": 220.0}),
        ("Line", NEW_LINE, {"s_nom": 900.0}),
        ("Generator", AT_HAMBURG, {"p_nom": 100.0, "p_nom_extendable": True}),
        ("Load", AT_HAMBURG, {"p_set": 50.0}),
        ("Store", AT_HAMBURG, {"e_nom": 10.0}),
        ("StorageUnit", AT_HAMBURG, {"p_nom": 10.0, "max_hours": 6.0}),
        ("ShuntImpedance", AT_HAMBURG, {"b": 0.1}),
        ("Link", TWO_BUSES, {"p_nom": 100.0, "efficiency": 0.9}),
        ("Process", TWO_BUSES, {"p_nom": 100.0, "rate1": 0.5}),
        ("Transformer", TWO_BUSES | {"x": 0.1}, {"tap_ratio": 1.1}),
        ("Carrier", {"co2_emissions": 0.2}, {"nice_name": "Hard coal"}),
        ("GlobalConstraint", {"sense": "<="}, {"constant": 5.0}),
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
        ({"type": "LineType", "name": "l"}, "Input should be"),
        (
            {"type": "Link", "name": "l", "values": TWO_BUSES | {"bus2": "?"}},
            "does not exist",
        ),
        (
            {"type": "Line", "name": "l", "values": NEW_LINE | {"bus2": "Berlin"}},
            "no input attribute",
        ),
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


def test_a_link_can_get_and_lose_a_third_bus(call: Any) -> None:
    ref = {"type": "Link", "name": "chp"}
    call("create_components", components=[ref | {"values": TWO_BUSES}])
    third = {"bus2": "Berlin", "efficiency2": 0.4}
    call("update_components", components=[ref | {"values": third}])
    (item,) = call("get_components", type="Link", names=["chp"])["items"]
    assert item["values"].items() >= third.items()
    attributes = {a["name"]: a for a in call("describe_type", type="Link")}
    assert not attributes["bus2"]["required"]

    call("update_components", components=[ref | {"values": {"bus2": ""}}])
    (item,) = call("get_components", type="Link", names=["chp"])["items"]
    assert "bus2" not in item["values"]
    call("undo")
    call("undo")
    assert "bus2" not in {a["name"] for a in call("describe_type", type="Link")}


def test_pages_go_through_all_types(call: Any) -> None:
    everything = call("get_components")
    names = [item["name"] for item in everything["items"]]
    assert everything["total"] == len(names)
    pages = [
        call("get_components", limit=7, offset=offset)["items"]
        for offset in range(0, len(names) + 7, 7)
    ]
    assert [item["name"] for page in pages for item in page] == names


def test_large_networks_are_read_and_edited_quickly(
    call: Any, session: Session
) -> None:
    n = pypsa.Network(snapshots=range(24))
    buses = [f"bus {i}" for i in range(1000)]
    n.add("Bus", buses, x=range(1000))
    n.add("Generator", buses, suffix=" gas", bus=buses, p_nom=range(1000))
    n.add("Load", buses, suffix=" load", bus=buses, p_set=np.ones((24, 1000)))
    session.replace_network(n, None)
    started = time.monotonic()
    ref = {"type": "Generator", "name": "bus 7 gas"}
    call("update_components", components=[ref | {"values": {"p_nom": 1}}])
    items = call("get_components", limit=10_000)["items"]
    # It takes about 0.1 s. The first version needed 5 s.
    assert time.monotonic() - started < 2
    assert len(items) == 3000
    assert items[-1]["series_attributes"] == ["p_set"]


def test_deleting_a_carrier_says_who_uses_it(call: Any) -> None:
    ref = {"type": "Carrier", "name": "lignite"}
    reason = call("delete_components", components=[ref])["reason"]
    assert "2 components still use it" in reason


def test_many_components_change_at_once(call: Any, session: Session) -> None:
    n = session.network
    loads = n.loads_t.p_set.copy()
    call("change_many", type="Load", attribute="p_set", change="multiply", value=1.1)
    pd.testing.assert_frame_equal(session.network.loads_t.p_set, loads * 1.1)

    some = {"type": "Generator", "names": ["Munich gas", "Frankfurt gas"]}
    call("change_many", **some, attribute="marginal_cost", change="set", value=50)
    call("change_many", **some, attribute="marginal_cost", change="add", value=5)
    costs = session.network.generators.marginal_cost
    assert costs[some["names"]].tolist() == [55, 55]
    assert costs["Berlin lignite"] == n.generators.marginal_cost["Berlin lignite"]

    call("change_many", **some, attribute="p_nom_max", change="multiply", value=0)
    assert session.network.generators.p_nom_max[some["names"]].tolist() == [0, 0]
    assert "Generator 'Munich gas'" in session.log[-1].summary

    with pytest.raises(ActionError, match="no input number 'carrier'"):
        call("change_many", **some, attribute="carrier", change="add", value=5)
    with pytest.raises(ActionError, match="does not exist"):
        call(
            "change_many",
            type="Bus",
            names=["Paris"],
            attribute="x",
            change="set",
            value=2,
        )


def test_a_new_component_like_another_one(call: Any, session: Session) -> None:
    call(
        "set_scenarios",
        weights={"low": 0.5, "high": 0.5},
    )
    values = {"p_max_pu": 0.1, "marginal_cost": 2.0}
    wind = {"type": "Generator", "name": "Hamburg wind"}
    call(
        "update_components",
        components=[{**wind, "values": {"marginal_cost": 7.0}}],
        scenario="high",
    )
    new = {"type": "Generator", "name": "Berlin wind", "like": "Hamburg wind"}
    made = call(
        "create_components",
        components=[{**new, "values": {"bus": "Berlin", "p_nom": 500}}],
    )
    assert made == {"created": ["Berlin wind"], "notes": []}
    n = session.network
    for scenario, cost in (("low", 0.5), ("high", 7.0)):
        row = n.generators.loc[(scenario, "Berlin wind")]
        assert (row.bus, row.carrier, row.p_nom, row.marginal_cost) == (
            "Berlin",
            "wind",
            500,
            cost,
        )
        profile = n.generators_t.p_max_pu
        assert (
            profile[scenario, "Berlin wind"] == profile[scenario, "Hamburg wind"]
        ).all()
    # What is given counts more, and the size is never copied.
    other = {**new, "name": "Munich wind", "values": {"bus": "Munich", **values}}
    assert call("create_components", components=[other])["notes"] == []
    assert ("low", "Munich wind") not in n.generators_t.p_max_pu
    assert n.generators.loc[("low", "Munich wind"), ["p_nom", "p_max_pu"]].tolist() == [
        0,
        0.1,
    ]
    with pytest.raises(ActionError, match="'Hamburg' does not exist"):
        call(
            "create_components", components=[{**other, "name": "x", "like": "Hamburg"}]
        )
    assert "x" not in call.names("Generator")


def test_a_wind_farm_without_a_profile_is_noted(call: Any) -> None:
    farm = {
        "type": "Generator",
        "name": "farm",
        "values": {"bus": "Berlin", "carrier": "wind"},
    }
    [note] = call("create_components", components=[farm])["notes"]
    assert "farm has no profile" in note


def test_like_leaves_out_what_belongs_to_one_place(call: Any, session: Session) -> None:
    n = session.network
    hours = n.snapshots
    n.add(
        "StorageUnit",
        "dam",
        bus="Munich",
        carrier="hydro",
        p_nom=10000,
        max_hours=50,
        efficiency_dispatch=0.9,
        inflow=pd.Series(5000.0, index=hours),
        state_of_charge_initial=9e5,
        state_of_charge_set=pd.Series(1.0, index=hours),
    )
    n.generators.loc["Hamburg wind", ["p_nom_max", "p_nom_min", "e_sum_max"]] = (
        300,
        9,
        7,
    )
    n.generators.loc["Hamburg wind", "p_nom_extendable"] = True
    n.generators.loc["Hamburg wind", ["overnight_cost", "lifetime"]] = 1e6, 25.0
    n.lines["capital_cost"] = 1000.0
    n.lines["overnight_cost"] = 5e5
    ends = {"bus0": "Hamburg", "bus1": "Munich"}
    call(
        "create_components",
        components=[
            {
                "type": "StorageUnit",
                "name": "pond",
                "like": "dam",
                "values": {"bus": "Berlin", "p_nom": 1},
            },
            {
                "type": "Generator",
                "name": "farm",
                "like": "Hamburg wind",
                "values": {"bus": "Berlin"},
            },
            {"type": "Line", "name": "new", "like": "Berlin-Munich", "values": ends},
            {"type": "Bus", "name": "Bonn", "like": "Berlin"},
        ],
    )
    n = session.network
    pond = n.storage_units.loc["pond"]
    assert (pond.max_hours, pond.efficiency_dispatch, pond.carrier) == (
        50,
        0.9,
        "hydro",
    )
    assert pond.state_of_charge_initial == pond.inflow == 0
    assert "pond" not in n.storage_units_t.inflow
    assert "pond" not in n.storage_units_t.state_of_charge_set
    farm = n.generators.loc["farm"]
    assert farm.p_nom_extendable and farm.p_nom_max == 300
    assert (farm.overnight_cost, farm.lifetime) == (1e6, 25)
    assert farm.p_nom_min == 0 and farm.e_sum_max == np.inf
    line = n.lines.loc["new"]
    assert line.carrier == "AC" and line.x == line.r == line.capital_cost == 0
    assert line.overnight_cost != 5e5
    assert tuple(n.buses.loc["Bonn", ["x", "y", "v_nom"]]) == (0, 0, 380)


def test_a_limit_and_its_factors_are_one_step(call: Any, session: Session) -> None:
    values = {"type": "primary_energy", "sense": "<=", "constant": 5}
    limit = {"type": "GlobalConstraint", "name": "limit", "values": values}
    factor = {"type": "Carrier", "name": "gas", "values": {"co2_emissions": 0.2}}
    unknown = factor | {"name": "none"}
    with pytest.raises(ActionError):
        call("create_components", components=[limit], updates=[unknown])
    assert session.network.global_constraints.empty

    call("create_components", components=[limit], updates=[factor])
    assert session.network.carriers.co2_emissions["gas"] == 0.2
    call("undo")
    assert session.network.carriers.co2_emissions["gas"] == 0
    assert session.network.global_constraints.empty
