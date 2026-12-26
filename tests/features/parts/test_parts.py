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
    small("show_cases", scenarios=["windy"])
    assert value(small, "Load", "l", "p_set") == [1, 2, 3]
    small("change_many", type="Load", attribute="p_set", change="multiply", value=2)
    assert value(small, "Load", "l", "p_set") == [2, 4, 6]
    small("show_cases", scenarios=["calm"])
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
        small("show_cases", scenarios=[scenario])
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
    small("show_cases", scenarios=["windy"])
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
    small("show_cases", scenarios=["windy"])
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
    small("show_cases", periods=[2040])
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
    small("show_cases", scenarios=["windy"], periods=[2040])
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
    assert proposal["parts"][0].startswith("Investment periods: 2030 (10 years")
    small("apply_proposal", version=proposal["version"])
    assert session.network.has_periods


def test_the_example_with_scenarios(small: Any) -> None:
    small("new_network", template="example")
    small("set_scenarios", weights=HALVES)
    before = small("get_state")["network"]["counts"]
    small("show_cases", scenarios=["windy"])
    small(
        "change_many", type="Generator", attribute="p_nom", change="multiply", value=2
    )
    assert small("get_state")["network"]["counts"] == before
    solve(small)
    assert small("get_statistics")["carriers"]


def test_the_proposal_shows_what_differs_between_scenarios(small: Any) -> None:
    small("set_scenarios", weights=HALVES)
    small.session.preview = True

    def agent(scenario: str | None, type_: str = "Generator", **values: Any) -> None:
        name = "l" if type_ == "Load" else "cheap"
        edit(small, name, type_, actor="agent", values=values, scenario=scenario)

    agent("calm", marginal_cost=61)
    agent("windy", p_nom_max=100)
    agent("calm", "Load", p_set=7)
    agent("windy", "Load", p_set=999)
    agent(None, efficiency=0.5)
    changes = small("get_proposal")["changes"]
    shown = {
        (v["attribute"], v["scenario"], v["after"])
        for change in changes
        for v in change["values"]
    }
    assert shown == {
        ("marginal_cost", "calm", 61),
        ("p_nom_max", "windy", 100),
        ("p_set", "calm", 7),
        ("p_set", "windy", 999),
        ("efficiency", None, 0.5),
    }
    load = {"type": "Load", "name": "new", "values": {"bus": "b", "p_set": 1}}
    small("create_components", actor="agent", components=[load])
    edit(small, "new", actor="agent", values={"p_set": 2}, scenario="windy")
    (added,) = [c for c in small("get_proposal")["changes"] if c["kind"] == "added"]
    after = {(v["scenario"], v["after"]) for v in added["values"]}
    assert after == {("calm", 1), ("windy", 2)}


def test_the_agent_looks_into_its_own_scenarios(small: Any, session: Session) -> None:
    session.preview = True
    small("set_scenarios", actor="agent", weights=HALVES)
    edit(small, "l", actor="agent", values={"p_set": 9}, scenario="windy")
    found = small("get_components", actor="agent", type="Load", scenario="windy")
    assert found["items"][0]["values"]["p_set"] == 9
    small("show_cases", actor="agent", scenarios=["windy"])
    found = small("get_components", actor="agent", type="Load")
    assert found["items"][0]["values"]["p_set"] == 9


def test_a_series_at_the_default_overrides_the_value_of_others(small: Any) -> None:
    small("set_scenarios", weights=HALVES)
    edit(small, "cheap", "Generator", values={"p_max_pu": 0.4})
    values = {"p_max_pu": [1, 1, 1]}
    edit(small, "cheap", "Generator", values=values, scenario="windy")
    # The cheap generator can only cover the demand of 5 MW where it is available.
    solve(small)
    prices = []
    for scenario in HALVES:
        small("show_cases", scenarios=[scenario])
        prices.append(small("get_statistics")["prices"][0]["price"])
    assert prices == pytest.approx([50, 20])
    small("save_network", path="default.nc")
    small("load_network", path="default.nc")
    small("show_cases", scenarios=["calm"])
    assert value(small, "Generator", "cheap", "p_max_pu") == 0.4
    small("show_cases", scenarios=["windy"])
    assert value(small, "Generator", "cheap", "p_max_pu") is None  # The default.


def test_a_value_that_is_not_set_is_no_series(small: Any) -> None:
    small("set_scenarios", weights=HALVES)
    values = {"p_set": [1, 2, 3]}
    edit(small, "cheap", "Generator", values=values, scenario="windy")
    assert value(small, "Generator", "cheap", "p_set") is None
    small("show_cases", scenarios=["windy"])
    assert value(small, "Generator", "cheap", "p_set") == [1, 2, 3]


def test_a_lifetime_is_the_same_in_all_scenarios(small: Any) -> None:
    small("set_scenarios", weights=HALVES)
    values = {"lifetime": 20}
    with pytest.raises(ActionError, match="'lifetime' must be the same"):
        edit(small, "cheap", "Generator", values=values, scenario="windy")
    edit(small, "cheap", "Generator", values=values)
    solve(small)


def test_results_keep_their_scenarios_after_undo(small: Any) -> None:
    small("set_scenarios", weights=HALVES)
    solve(small)
    small("undo")
    assert small("get_state")["parts"]["scenarios"] == []
    small("show_cases", scenarios=["windy"])
    results = small("get_state")["results"]
    assert (results["scenario"], results["scenarios"]) == ("windy", ["calm", "windy"])
