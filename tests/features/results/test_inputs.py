"""Statistics of the inputs, which need no optimization."""

from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.results.analysis import INPUT_METRICS

HOURS = np.linspace(1, 3, 48)
WIND = np.abs(np.sin(np.arange(48) / 5))


@pytest.fixture
def unsolved(call: Any, session: Session) -> Any:
    """Two countries with power and heat, over two days with weights."""
    n = pypsa.Network(snapshots=pd.date_range("2030-01-01", periods=48, freq="h"))
    n.snapshot_weightings.loc[:] = HOURS[:, None]
    for country, x in {"DE": 10, "FR": 2}.items():
        n.add("Bus", country, carrier="AC", x=x, y=50, country=country)
        n.add("Load", f"{country} town", bus=country, p_set=50.0 + x)
    n.add("Bus", "DE heat", carrier="heat", x=10, y=50, country="DE")
    n.add("Load", "DE homes", bus="DE heat", p_set=np.arange(48.0))
    n.add("Load", "DE closed", bus="DE", p_set=999.0, active=False)
    wind = {"carrier": "wind", "p_max_pu": WIND}
    n.add("Generator", "DE wind", bus="DE", p_nom=200.0, marginal_cost=1.0, **wind)
    new = {"p_nom_extendable": True, "p_nom_max": 700.0}
    costs = {"overnight_cost": 1000.0, "discount_rate": 0.07, "lifetime": 25.0}
    n.add("Generator", "FR wind", bus="FR", marginal_cost=3.0, **wind, **new, **costs)
    n.add(
        "Generator",
        "DE gas",
        bus="DE",
        carrier="gas",
        p_nom=90.0,
        capital_cost=5.0,
        marginal_cost=np.linspace(40, 60, 48),
    )
    pump = {"bus0": "DE", "bus1": "DE heat", "carrier": "heat pump"}
    n.add("Link", "pump", **pump, efficiency=3.0, p_nom=10.0)
    n.add("Line", "DE-FR", bus0="DE", bus1="FR", x=0.1, s_nom=40.0, carrier="AC")
    n.add("Store", "battery", bus="FR", carrier="battery", e_nom=100.0)
    session.replace_network(n, None)
    return call


def totals(call: Any, metric: str, **arguments: Any) -> dict[str, float]:
    found = call("get_analysis", metric=metric, **arguments)
    assert not found["outdated"]
    return {group["key"]: group["total"] for group in found["groups"]}


def test_each_statistic_of_the_inputs(unsolved: Any) -> None:
    hours = HOURS.sum()
    power = {"bus_carrier": ["AC"]}
    found = totals(unsolved, "demand", group_by="country", where=power)
    assert found == pytest.approx({"DE": 60 * hours, "FR": 52 * hours})
    heat = totals(unsolved, "demand", group_by="bus_carrier")["heat"]
    assert heat == pytest.approx(HOURS @ np.arange(48))
    assert totals(unsolved, "available_energy") == pytest.approx(
        {"wind": 200 * HOURS @ WIND, "gas": 90 * hours}
    )
    share = 100 * HOURS @ WIND / hours
    # Gas is always available, which would hide the wind.
    assert totals(unsolved, "availability") == pytest.approx({"wind": share})
    installed = {"wind": 200, "gas": 90, "heat pump": 10}
    assert totals(unsolved, "installed_capacity") == pytest.approx(installed)
    assert totals(unsolved, "installed_storage") == {"battery": 100}
    assert totals(unsolved, "expansion_limit") == {"wind": 700}
    annuity = 1000 * 0.07 / (1 - 1.07**-25) * hours / 8760
    assert totals(unsolved, "investment_cost") == pytest.approx({"wind": annuity})
    gas = HOURS @ np.linspace(40, 60, 48) / hours
    # The pump has no cost, which is not the same as a cost of zero.
    assert totals(unsolved, "marginal_cost") == pytest.approx({"wind": 2, "gas": gas})
    assert totals(unsolved, "installed_cost") == pytest.approx({"gas": 450})


def test_unlimited_capacities_do_not_hide_the_others(unsolved: Any) -> None:
    shedding: Any = {"type": "Generator", "name": "shedding"}
    shedding["values"] = {"bus": "DE", "carrier": "load", "p_nom": "inf"}
    before = {metric: totals(unsolved, metric) for metric in INPUT_METRICS}
    unsolved("create_components", components=[shedding])
    for metric in INPUT_METRICS:
        found = totals(unsolved, metric)
        found.pop("load", None)
        assert found == pytest.approx(before[metric]), metric
    assert "load" not in totals(unsolved, "installed_capacity")
    found = unsolved("get_analysis_over_time", metric="available_energy")
    assert {part["key"] for part in found["parts"]} == {"wind", "gas"}


def test_capacity_is_what_reaches_one_kind_of_bus(unsolved: Any) -> None:
    where = {"bus_carrier": ["heat"]}
    assert totals(unsolved, "installed_capacity", where=where) == {"heat pump": 30}
    values = {"p_nom_extendable": True, "p_nom_max": 20, "capital_cost": 300}
    pump = {"type": "Link", "name": "pump", "values": values}
    unsolved("update_components", components=[pump])
    assert totals(unsolved, "expansion_limit", where=where) == {"heat pump": 60}
    power = totals(unsolved, "expansion_limit", where={"bus_carrier": ["AC"]})
    assert power == {"wind": 700, "heat pump": -20}
    assert totals(unsolved, "expansion_limit")["heat pump"] == 20


def test_a_mark_has_only_what_it_counts(unsolved: Any) -> None:
    found = unsolved(
        "find_result_components",
        metric="installed_capacity",
        where={"bus_carrier": ["AC"]},
        groups={"country": ["DE"]},
    )
    assert {ref["name"] for ref in found} == {"DE wind", "DE gas", "pump"}


def test_means_are_the_same_in_all_charts(unsolved: Any, session: Session) -> None:
    session.network.snapshot_weightings["objective"] = np.arange(48.0)
    session.mark_changed()
    found = unsolved("get_analysis_over_time", metric="availability")
    assert found["parts"][0]["mean"] == pytest.approx(
        totals(unsolved, "availability")["wind"]
    )


def test_inputs_over_time(unsolved: Any) -> None:
    for metric, expected in {
        "demand": {"DE": 60, "DE heat": np.arange(48), "FR": 52},
        "available_energy": {"DE": 200 * WIND + 90, "FR": 0 * WIND},
        "availability": {"DE": 100 * WIND, "FR": 100 * WIND},
        "marginal_cost": {"DE": np.linspace(41, 61, 48) / 2, "FR": 3},
    }.items():
        arguments: Any = {"metric": metric, "split_by": "bus", "points": 48}
        found = unsolved("get_analysis_over_time", **arguments)
        for part in found["parts"]:
            values = np.broadcast_to(expected[part["key"]], 48)
            assert part["values"] == pytest.approx(values), (metric, part["key"])
    pattern = unsolved("get_day_pattern", metric="availability", part="wind")
    assert pattern["values"][5] == pytest.approx([100 * WIND[5], 100 * WIND[29]])


def test_all_can_be_grouped_and_found(unsolved: Any) -> None:
    choices = unsolved("get_analysis_choices", source="inputs")
    assert [metric["key"] for metric in choices["metrics"]] == INPUT_METRICS
    assert choices["snapshots"]["count"] == 48
    for metric in INPUT_METRICS:
        for grouping in choices["groupings"]:
            unsolved("get_analysis", metric=metric, group_by=grouping["key"])
    found = unsolved(
        "find_result_components",
        metric="expansion_limit",
        groups={"carrier": ["wind"]},
    )
    # The other wind farm cannot expand, so it is not behind the bar.
    assert found == [{"type": "Generator", "name": "FR wind"}]


def test_they_follow_each_edit_and_need_no_run(unsolved: Any) -> None:
    assert totals(unsolved, "installed_capacity")["wind"] == 200
    change = {"type": "Generator", "name": "DE wind", "values": {"p_nom": 300}}
    unsolved("update_components", components=[change])
    assert totals(unsolved, "installed_capacity")["wind"] == 300
    unsolved("undo")
    assert totals(unsolved, "installed_capacity")["wind"] == 200
    with pytest.raises(ActionError, match="Call optimize"):
        unsolved("get_analysis", metric="supply")
    with pytest.raises(ActionError, match="no `step`"):
        unsolved("get_analysis", metric="demand", step="optimize")


def test_the_agent_sees_what_it_proposes(unsolved: Any, session: Session) -> None:
    session.preview = True
    change = {"type": "Generator", "name": "DE wind", "values": {"p_nom": 300}}
    unsolved("update_components", actor="agent", components=[change])
    found = unsolved("get_analysis", actor="agent", metric="installed_capacity")
    assert {group["key"]: group["total"] for group in found["groups"]}["wind"] == 300
    assert totals(unsolved, "installed_capacity")["wind"] == 200


def test_one_scenario_and_period_at_a_time(unsolved: Any) -> None:
    change: Any = {"type": "Generator", "name": "DE gas"}
    change["values"] = {"build_year": 2040, "lifetime": 20}
    unsolved("update_components", components=[change])
    unsolved("set_investment_periods", years=[2030, 2040])
    assert "gas" not in totals(unsolved, "installed_capacity")
    before = totals(unsolved, "demand")
    unsolved("show_cases", periods=[2040])
    assert totals(unsolved, "installed_capacity")["gas"] == 90
    assert totals(unsolved, "demand") == pytest.approx(before)
    unsolved("set_scenarios", weights={"low": 0.5, "high": 0.5})
    load: Any = {"type": "Load", "name": "FR town", "values": {"p_set": 500}}
    unsolved("update_components", components=[load], scenario="high")
    assert totals(unsolved, "demand") == pytest.approx(before)
    unsolved("show_cases", scenarios=["high"])
    found = totals(unsolved, "demand", group_by="bus")
    assert found["FR"] == pytest.approx(500 * HOURS.sum())


def test_an_empty_network_has_none(call: Any) -> None:
    call("new_network", hours=3)
    call("get_analysis_choices", source="inputs")
    for metric in INPUT_METRICS:
        assert totals(call, metric) == {}


def test_show_them(unsolved: Any, session: Session) -> None:
    unsolved("show_statistics", metric="demand")
    # The GUI has the same default, and can change it with the selection.
    assert session.view_requests[-1]["arguments"]["group_by"] is None
    unsolved("show_statistics", metric="availability", chart="days", part="wind")
    unsolved("show_statistics", metric="demand", chart="time", snapshot=30, span="Day")
    unsolved("show_statistics", metric="marginal_cost", chart="map")
    unsolved("open_panel", panel="input_statistics")
    with pytest.raises(ActionError, match="needs a `span`"):
        unsolved("show_statistics", metric="demand", chart="time", snapshot=30)
    with pytest.raises(ActionError, match="no values over time"):
        unsolved("show_statistics", metric="installed_capacity", chart="time")


def test_the_inputs_in_a_few_numbers(unsolved: Any) -> None:
    found = unsolved("get_statistics", source="inputs")
    counts = {each["type"]: each["count"] for each in found["counts"]}
    expected = {"Bus": 3, "Line": 1, "Link": 1, "Generator": 3, "Load": 4, "Store": 1}
    assert counts == expected
    assert found["generation"] == [{"unit": "MW", "amount": 290}]
    assert found["storage"] == [{"unit": "MWh", "amount": 100}]
    [demand] = found["demand"]
    # What is not active has no demand.
    assert demand["amount"] == pytest.approx(HOURS @ (112 + np.arange(48)))
    assert demand["peak"] == pytest.approx(112 + 47)
    assert (found["snapshots"], found["hours"]) == (48, pytest.approx(HOURS.sum()))

    rows = {(row["type"], row["carrier"]): row for row in found["technologies"]}
    # Generators come first, and the grid at the end.
    first, *_, last = rows
    assert (first, last) == (("Generator", "wind"), ("Line", "AC"))
    wind, gas = rows["Generator", "wind"], rows["Generator", "gas"]
    assert (wind["count"], wind["capacity"]) == (2, 200)
    assert (wind["expansion_limit"], gas["expansion_limit"]) == (700, None)
    assert wind["availability"] == pytest.approx(HOURS @ WIND / HOURS.sum())
    assert (wind["marginal_cost"], gas["availability"]) == (pytest.approx(2), None)
    assert rows["Store", "battery"]["capacity_unit"] == "MWh"


def test_the_inputs_of_a_selection(unsolved: Any) -> None:
    bus = [{"type": "Bus", "name": "DE heat"}]
    found = unsolved("get_statistics", source="inputs", components=bus)
    counts = {each["type"]: each["count"] for each in found["counts"]}
    assert counts == {"Bus": 1, "Link": 1, "Load": 1}
    assert found["generation"] == []
    assert found["demand"][0]["peak"] == 47
    one = [{"type": "Generator", "name": "DE gas"}]
    found = unsolved("get_statistics", source="inputs", components=one)
    assert found["counts"] == [{"type": "Generator", "count": 1}]
    with pytest.raises(ActionError):
        unsolved(
            "get_statistics",
            source="inputs",
            components=[{"type": "Bus", "name": "Atlantis"}],
        )


def test_the_inputs_count_all_parts_of_a_composite(call: Any) -> None:
    storage = [{"type": "Composite", "name": "Hamburg storage"}]
    found = call("get_statistics", source="inputs", components=storage)
    counts = {each["type"]: each["count"] for each in found["counts"]}
    # The bus inside, but not Hamburg.
    assert counts == {"Bus": 1, "Link": 2, "Store": 1}


def test_the_inputs_of_other_units_are_apart(call: Any, session: Session) -> None:
    n = pypsa.Network()
    n.add("Bus", "power", carrier="AC")
    n.add("Bus", "carbon", carrier="CO2", unit="t_co2")
    n.add("Generator", "plant", bus="power", p_nom=5.0)
    n.add("Generator", "shedding", bus="power", p_nom=np.inf)
    n.add("Store", "tank", bus="carbon", e_nom=70.0)
    n.add("Store", "battery", bus="power", e_nom=3.0)
    session.replace_network(n, None)
    found = call("get_statistics", source="inputs")
    assert found["generation"] == [{"unit": "MW", "amount": 5}]
    storage = [{"unit": "t", "amount": 70}, {"unit": "MWh", "amount": 3}]
    assert found["storage"] == storage
    assert found["demand"] == []


def test_the_inputs_of_an_empty_network(call: Any, session: Session) -> None:
    session.replace_network(pypsa.Network(), None)
    found = call("get_statistics", source="inputs")
    assert (found["counts"], found["technologies"]) == ([], [])


def test_loads_that_only_give_are_no_demand(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(4))
    n.add("Bus", "power", carrier="AC")
    n.add("Bus", "carbon", carrier="CO2", unit="t_co2")
    n.add("Load", "town", bus="power", p_set=10.0)
    n.add("Load", "rooftop", bus="power", p_set=-10.0)
    n.add("Load", "emission", bus="carbon", p_set=-3.0)
    session.replace_network(n, None)
    demand = {"unit": "MWh", "amount": 40, "peak": 10, "peak_unit": "MW"}
    assert call("get_statistics", source="inputs")["demand"] == [demand]
