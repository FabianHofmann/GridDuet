from typing import Any

import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.features.results.analysis import METRICS


def test_show_overview(call: Any, session: Any) -> None:
    berlin = [{"type": "Bus", "name": "Berlin"}]
    with pytest.raises(ActionError, match="Call optimize"):
        call("show_overview")
    call("optimize")
    call.wait_for_run()
    call("show_overview", components=berlin, snapshot=23, drawing="map")
    assert session.selection == berlin
    call("show_overview", view="components", type="Generator")
    assert session.selection == berlin
    with pytest.raises(ActionError, match="of the type Store"):
        call("show_overview", view="components", type="Store")
    call("show_overview", components=[])
    assert session.selection == []
    line = {"type": "Line", "name": "Berlin-Munich"}
    for wrong, reason in (
        ({"snapshot": 24}, "only 24 snapshots"),
        ({"components": [{"type": "Bus", "name": "Atlantis"}]}, "Atlantis"),
        (
            {"components": [line], "view": "components", "type": "Generator"},
            "Nothing selected",
        ),
        ({"span": "Day"}, "not longer"),
        ({"type": "Store"}, "only for the view components"),
        ({"view": "technologies", "span": "Day"}, "only for the view time"),
        # One has no table, the other no components.
        ({"view": "components", "type": "Load"}, "Load"),
        ({"view": "components", "type": "Transformer"}, "Transformer"),
    ):
        with pytest.raises(ActionError, match=reason):
            call("show_overview", **wrong)
    assert session.selection == []


def test_show_statistics(call: Any, session: Any) -> None:
    call("new_network", template="example")
    call("optimize")
    call.wait_for_run()
    call("show_statistics", metric="total_cost", chart="map")
    # The GUI has the same default, and can change it with the selection.
    assert session.view_requests[-1]["arguments"]["group_by"] is None
    call("show_statistics", metric="supply", split_by="type")
    call("show_statistics", metric="price", chart="time", snapshot=3)
    for wrong, reason in (
        ({"chart": "time"}, "over time"),
        ({"chart": "map", "group_by": "carrier"}, "no place"),
        ({"group_by": "colour"}, "Cannot group"),
        ({"chart": "map", "split_by": "type"}, "split_by"),
        ({"where": {"carrier": ["tea"]}}, "tea"),
        ({"where": {"bus": ["Berlin"]}}, "components"),
        ({"where": {"bus_carrier": ["AC"]}}, "Use select with"),
        ({"where": {"colour": ["red"]}}, "Cannot group"),
        ({"save_csv": True}, "only for table"),
        ({"snapshot": 1}, "only for time"),
        ({"components": [{"type": "Bus", "name": "Atlantis"}]}, "Atlantis"),
        ({"part": "wind"}, "only for days"),
        ({"metric": "price", "split_by": "type"}, "no sum"),
        ({"split_by": "carrier"}, "must differ"),
        ({"metric": "price", "chart": "duration", "snapshot": 1}, "needs a"),
        ({"metric": "price", "chart": "time", "span": "Week"}, "not longer"),
        ({"metric": "supply", "chart": "days"}, "two days"),
    ):
        with pytest.raises(ActionError, match=reason):
            call("show_statistics", **({"metric": "total_cost"} | wrong))

    # Like the overview, it shows what is selected.
    berlin = [{"type": "Bus", "name": "Berlin"}]
    call("show_statistics", metric="supply", components=berlin)
    assert session.selection == berlin
    call("show_statistics", metric="price")
    assert session.selection == berlin
    call("show_statistics", metric="price", components=[])
    assert session.selection == []


def test_a_selected_energy_carrier_has_its_own_numbers(call: Any, session: Any) -> None:
    """They are those of `n.statistics` with a `bus_carrier`, see test_analysis."""

    def totals(metric: str, **about: Any) -> dict[str, Any]:
        found = call("get_analysis", metric=metric, limit=99, **about)
        return {
            g["key"]: pytest.approx(g["total"], nan_ok=True) for g in found["groups"]
        }

    heat = {"type": "Bus", "name": "warmth", "values": {"carrier": "heat"}}
    pump = {"bus0": "Berlin", "bus1": "warmth", "carrier": "heat pump"}
    pump |= {"efficiency": 3, "p_nom": 50}
    homes = {"bus": "warmth", "p_set": 30}
    call(
        "create_components",
        components=[
            heat,
            {"type": "Link", "name": "pump", "values": pump},
            {"type": "Load", "name": "homes", "values": homes},
        ],
    )
    call("optimize")
    call.wait_for_run()
    for kind in ("AC", "heat", "hydrogen"):
        call("select", groups=[{"group": "bus_carrier", "label": kind}])
        buses = [ref for ref in session.selection if ref["type"] == "Bus"]
        # PyPSA counts capacities as negative where a link takes power, see below.
        capacities = {"capacity", "installed_capacity", "expansion_limit"}
        for metric in METRICS.keys() - capacities:
            wanted = totals(metric, where={"bus_carrier": [kind]})
            assert totals(metric, components=session.selection) == wanted, metric
            assert totals(metric, components=buses) == wanted, metric


def test_the_capacity_of_a_selection(call: Any, session: Any) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.add("Bus", ["a", "b", "c"], carrier="AC")
    n.add("Bus", "warmth", carrier="heat")
    n.add("Generator", "gas", bus="a", carrier="gas", p_nom=500, marginal_cost=1)
    n.add("Load", ["b load", "c load"], bus=["b", "c"], p_set=10)
    n.add("Load", "homes", bus="warmth", p_set=30)
    n.add("Line", "b-c", bus0="b", bus1="c", x=0.1, s_nom=60)
    dc = {"p_nom_extendable": True, "p_nom_min": 100, "capital_cost": 1}
    n.add("Link", "a-b", bus0="a", bus1="b", carrier="DC", **dc)
    pump = {"carrier": "heat pump", "efficiency": 3, "p_nom": 50}
    n.add("Link", "pump", bus0="a", bus1="warmth", **pump)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()

    def capacity(*refs: str, metric: str = "capacity") -> dict[str, Any]:
        pairs = [ref.split("/") for ref in refs]
        components = [{"type": type_, "name": name} for type_, name in pairs]
        found = call("get_analysis", metric=metric, components=components)
        return {g["key"]: pytest.approx(g["total"]) for g in found["groups"]}

    # A link counts once, also between two buses, and with what it gives to the second.
    everything = {"gas": 500, "DC": 100, "heat pump": 50}
    assert capacity("Bus/a") == everything
    assert capacity("Bus/a", "Bus/b", "Bus/c") == everything
    assert capacity("Carrier/AC") == everything
    assert capacity("Bus/b") == {"DC": 100}
    assert capacity("Bus/warmth") == capacity("Carrier/heat") == {"heat pump": 150}
    assert capacity("Link/pump") == {"heat pump": 50}
    limits = capacity("Bus/a", "Bus/b", metric="expansion_limit")
    assert limits == {"DC": "inf"}
    # A line shows if it was selected, but not if it came with its buses.
    assert capacity("Line/b-c") == {"Line": 60}
    assert capacity("Bus/a", "Line/b-c") == everything | {"Line": 60}
    assert capacity("Bus/b", "Line/b-c") == {"DC": 100, "Line": 60}
    assert capacity("Bus/b", "Bus/c", "Line/b-c") == {"DC": 100}


def test_solver_settings_are_checked(call: Any, session: Any) -> None:
    call("set_solver_settings", options={"time_limit": 60})
    assert session.view_requests[-1]["arguments"]["options"] == {"time_limit": 60}
    with pytest.raises(ActionError, match="not installed"):
        call("set_solver_settings", solver="abacus")


def test_a_selection_can_leave_the_charts_as_they_are(call: Any, session: Any) -> None:
    munich = [{"type": "Bus", "name": "Munich"}]
    solar = [{"type": "Generator", "name": "Munich solar"}]

    def shown() -> Any:
        return session.shown_in_charts()["selection"]

    call("select", components=munich)
    assert (shown(), session.charted) == (munich, None)
    call("select", components=solar, keep_charts=True)
    assert (shown(), session.selection) == (munich, solar)
    call("select", components=[], keep_charts=True)
    assert shown() == munich

    # It follows a new name, but not one that is only proposed.
    session.preview = True
    renamed = [munich[0] | {"new_name": "Minga"}]
    call("update_components", actor="agent", components=renamed)
    assert shown() == munich
    call("discard_proposal")
    call("update_components", components=renamed)
    minga = [{"type": "Bus", "name": "Minga"}]
    assert shown() == minga
    call("show_statistics", metric="demand")
    assert session.view_requests[-1]["arguments"]["components"] == minga
    call.confirm(call("delete_components", components=minga))
    assert shown() == []

    call("select", components=solar[:0], keep_charts=True)
    call("select", groups=[{"group": "carrier", "label": "lignite"}])
    assert session.charted is None
    assert len(shown()) == 2
