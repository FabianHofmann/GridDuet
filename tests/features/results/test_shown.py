from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError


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
        ({"bus_carrier": "tea"}, "tea"),
        ({"components": [line], "bus_carrier": "AC"}, "Nothing selected"),
        ({"span": "Day"}, "not longer"),
        ({"type": "Store"}, "only for the view components"),
        ({"view": "technologies", "bus_carrier": "AC"}, "only for the view time"),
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
    assert session.view_requests[-1]["arguments"]["group_by"] == "bus"
    call("show_statistics", metric="supply", split_by="type", bus_carrier="*")
    call("show_statistics", metric="price", chart="time", snapshot=3)
    for wrong, reason in (
        ({"chart": "time"}, "over time"),
        ({"chart": "map", "group_by": "carrier"}, "no place"),
        ({"group_by": "colour"}, "Cannot group"),
        ({"chart": "map", "split_by": "type"}, "split_by"),
        ({"where": {"carrier": ["tea"]}}, "tea"),
        ({"where": {"bus": ["Berlin"]}}, "components"),
        ({"where": {"bus_carrier": ["AC"]}}, "on its own"),
        ({"where": {"colour": ["red"]}}, "Cannot group"),
        ({"bus_carrier": "tea"}, "tea"),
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


def test_the_main_energy_carrier_of_a_selection(call: Any, session: Any) -> None:
    call("new_network", template="example")
    call("optimize")
    call.wait_for_run()
    buses = session.network.buses
    for source in ("results", "inputs"):
        assert call("get_analysis_choices", source=source)["main_bus_carrier"] == "AC"
        for bus in ("Berlin", buses.index[buses.carrier != "AC"][0]):
            chosen = [{"type": "Bus", "name": bus}]
            found = call("get_analysis_choices", source=source, components=chosen)
            assert found["main_bus_carrier"] == buses.carrier[bus]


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
