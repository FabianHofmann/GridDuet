"""Scenarios and investment periods: set them, change them and look at each."""

from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

HALVES = {"calm": 0.5, "windy": 0.5}


@pytest.fixture
def small(session: Session, call: Any) -> Any:
    """One bus with two generators. The demand of 5 MW costs 20 per MWh."""
    call("new_network", hours=3)
    generator = {"type": "Generator", "values": {"bus": "b", "p_nom": 10}}
    cheap = {**generator, "name": "cheap"}
    cheap["values"] = {**generator["values"], "marginal_cost": 20}
    dear = {**generator, "name": "dear"}
    dear["values"] = {**generator["values"], "marginal_cost": 50, "p_nom": 100}
    call(
        "create_components",
        components=[
            {"type": "Bus", "name": "b"},
            {"type": "Load", "name": "l", "values": {"bus": "b", "p_set": 5}},
            cheap,
            dear,
        ],
    )
    return call


def value(call: Any, type_: str, name: str, attr: str) -> Any:
    items = call("get_components", type=type_, names=[name], include_series=True)
    (item,) = items["items"]
    return item.get("series", {}).get(attr, item["values"].get(attr))


def solve(call: Any) -> None:
    call("optimize")
    call.wait_for_run()
    assert call.session.run.status == "solved", call.session.run.message


def edit(call: Any, name: str, type_: str = "Load", **arguments: Any) -> None:
    values = arguments.pop("values")
    component = {"type": type_, "name": name, "values": values}
    call("update_components", components=[component], **arguments)


def test_values_change_in_one_scenario_or_in_all(small: Any) -> None:
    small("set_scenarios", weights=HALVES)
    assert small("get_state")["parts"]["scenario"] == "calm"
    edit(small, "l", values={"p_set": [1, 2, 3]}, scenario="windy")
    assert value(small, "Load", "l", "p_set") == 5
    small("show_part", scenario="windy")
    assert value(small, "Load", "l", "p_set") == [1, 2, 3]
    small("change_many", type="Load", attribute="p_set", change="multiply", value=2)
    assert value(small, "Load", "l", "p_set") == [2, 4, 6]
    small("show_part", scenario="calm")
    assert value(small, "Load", "l", "p_set") == 10
    small("undo")
    assert value(small, "Load", "l", "p_set") == 5


def test_components_are_the_same_in_all_scenarios(small: Any, session: Session) -> None:
    small("set_scenarios", weights=HALVES)
    link = {"type": "Link", "name": "k", "values": {"bus0": "b", "bus1": "c"}}
    link["values"] |= {"bus2": "d", "efficiency2": 0.4}
    buses = [{"type": "Bus", "name": name} for name in "cd"]
    small("create_components", components=[*buses, link])
    component = {"type": "Bus", "name": "c", "new_name": "e"}
    small("update_components", components=[component])
    for scenario in HALVES:
        small("show_part", scenario=scenario)
        assert value(small, "Link", "k", "bus1") == "e"
        assert value(small, "Link", "k", "efficiency2") == 0.4
    with pytest.raises(ActionError, match="already exists"):
        small("create_components", components=[link])
    small.confirm(small("delete_components", components=[{"type": "Bus", "name": "e"}]))
    assert small("get_state")["network"]["counts"]["Link"] == 0
    session.network.sanitize()


def test_results_of_each_scenario(small: Any) -> None:
    small("set_scenarios", weights={"calm": 0.25, "windy": 0.75})
    edit(small, "l", values={"p_set": 30}, scenario="windy")
    solve(small)
    state = small("get_state")
    # 3 hours: 5 MW for 20, or 10 MW for 20 and 20 MW for 50.
    objective = 0.25 * 3 * 100 + 0.75 * 3 * (200 + 1000)
    assert state["results"]["objective"] == pytest.approx(objective)
    assert small("get_statistics")["prices"][0]["price"] == pytest.approx(20)
    small("show_part", scenario="windy")
    assert small("get_state")["results"]["id"] != state["results"]["id"]
    found = small("get_statistics")
    assert found["prices"][0]["price"] == pytest.approx(50)
    assert found["total_cost"] == pytest.approx(3600)
    assert small("get_dispatch")["demand"] == pytest.approx([30, 30, 30])


def test_scenarios_survive_a_file(small: Any) -> None:
    small("set_scenarios", weights={"calm": 0.25, "windy": 0.75})
    edit(small, "l", values={"p_set": 7}, scenario="windy")
    solve(small)
    small("save_network", path="stochastic.nc")
    small("load_network", path="stochastic.nc")
    state = small("get_state")
    assert [s["weight"] for s in state["parts"]["scenarios"]] == [0.25, 0.75]
    assert state["results"] is not None
    small("show_part", scenario="windy")
    assert value(small, "Load", "l", "p_set") == 7


def test_probabilities_can_change_but_not_the_names(small: Any) -> None:
    with pytest.raises(ActionError, match="add up to 1"):
        small("set_scenarios", weights={"a": 0.5, "b": 0.4})
    small("set_scenarios", weights=HALVES)
    parts = small("set_scenarios", weights={"calm": 0.1, "windy": 0.9})
    assert [s["weight"] for s in parts["scenarios"]] == [0.1, 0.9]
    small("undo")
    weights = [s["weight"] for s in small("get_state")["parts"]["scenarios"]]
    assert weights == [0.5, 0.5]
    with pytest.raises(ActionError, match="other scenarios"):
        small("set_scenarios", weights={"a": 0.5, "b": 0.5})
    with pytest.raises(ActionError, match="no scenario 'a'"):
        edit(small, "l", values={"p_set": 1}, scenario="a")


def test_a_generator_exists_only_in_its_lifetime(small: Any) -> None:
    parts = small("set_investment_periods", years=[2030, 2040], discount_rate=0.05)
    first, second = parts["periods"]
    assert (first["years"], second["years"]) == (10, 10)
    assert first["weight"] == pytest.approx(8.108, abs=1e-3)
    assert second["weight"] == pytest.approx(first["weight"] / 1.05**10)
    edit(small, "cheap", "Generator", values={"build_year": 2020, "lifetime": 15})
    edit(small, "l", values={"p_set": [1, 2, 3, 4, 5, 6]})
    solve(small)
    state = small("get_state")
    assert state["results"]["periods"] == [2030, 2040]
    assert state["results"]["snapshots"]["count"] == 3
    assert small("get_dispatch")["demand"] == pytest.approx([1, 2, 3])
    assert small("get_statistics")["prices"][0]["price"] == pytest.approx(20)
    small("show_part", period=2040)
    assert small("get_dispatch")["demand"] == pytest.approx([4, 5, 6])
    found = small("get_statistics")
    assert found["prices"][0]["price"] == pytest.approx(50)
    assert found["total_cost"] == pytest.approx(15 * 50)
    capacity = sum(r["capacity"] for r in found["carriers"] if r["type"] == "Generator")
    assert capacity == 100
    small("save_network", path="periods.nc")
    small("load_network", path="periods.nc")
    assert small("get_state")["parts"]["periods"] == parts["periods"]


def test_periods_and_scenarios_together(small: Any) -> None:
    small("set_investment_periods", years=[2030, 2040])
    small("set_scenarios", weights=HALVES)
    edit(small, "l", values={"p_set": [1, 1, 1, 2, 2, 2]}, scenario="windy")
    solve(small)
    small("show_part", scenario="windy", period=2040)
    assert small("get_dispatch")["demand"] == pytest.approx([2, 2, 2])
    small("get_analysis", metric="supply")
    small("get_snapshot", index=2)
    small("get_results")


def test_csv_for_one_period_or_all(small: Any) -> None:
    small("set_investment_periods", years=[2030, 2040])

    def load(csv: str) -> Any:
        small("import_time_series", type="Load", attribute="p_set", csv=csv)
        return value(small, "Load", "l", "p_set")

    assert load("l\n1\n2\n3") == [1, 2, 3, 1, 2, 3]
    times = [f"2030-01-01 0{hour}:00" for hour in range(3)]
    rows = [f"{y},{t},{i}" for y in (2030, 2040) for i, t in enumerate(times)]
    assert load("\n".join(["period,timestep,l", *rows])) == [0, 1, 2, 0, 1, 2]
    with pytest.raises(ActionError, match="period 2040"):
        load("\n".join(["period,timestep,l", *rows[:3]]))
    with pytest.raises(ActionError, match="3 snapshots"):
        load("l\n1\n2")


def test_the_agent_proposes_scenarios(small: Any, session: Session) -> None:
    session.preview = True
    small("set_scenarios", actor="agent", weights=HALVES)
    edit(small, "l", actor="agent", values={"p_set": 9}, scenario="windy")
    proposal = small("propose_changes", actor="agent", title="Two winds")
    assert proposal["counts"] == {"added": 0, "changed": 1, "removed": 0}
    assert not session.network.has_scenarios
    small("apply_proposal", version=proposal["version"])
    assert list(session.network.scenarios) == ["calm", "windy"]
    small("set_investment_periods", actor="agent", years=[2030, 2040])
    proposal = small("propose_changes", actor="agent", title="Two periods")
    assert proposal["counts"]["changed"] == 0
    small("apply_proposal", version=proposal["version"])
    assert session.network.has_periods


def test_the_example_with_scenarios(small: Any) -> None:
    small("new_network", template="example")
    small("set_scenarios", weights=HALVES)
    before = small("get_state")["network"]["counts"]
    small("show_part", scenario="windy")
    small(
        "change_many", type="Generator", attribute="p_nom", change="multiply", value=2
    )
    assert small("get_state")["network"]["counts"] == before
    solve(small)
    assert small("get_statistics")["carriers"]
