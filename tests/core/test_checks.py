import re
from collections.abc import Iterator
from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest
import yaml
from pypsa.optimization.spec import _global_constraints

from gridduet.core import checks
from gridduet.core.example import build_example

LIMIT = """
constraints:
  {name}:
    description: at most this
    dims: [scenario, {dim}]
    where: {where}
    expression: {total} <= 500
"""


TOTAL = {
    "generator": "sum(generators_p, over=snapshot)",
    "carrier": "sum(sum(generators_p, over=snapshot), over=generator, "
    "by=generator[carrier])",
}


def limit(n: Any, name: str, dim: str, where: str) -> None:
    text = LIMIT.format(dim=dim, where=where, total=TOTAL[dim], name=name)
    n.optimize.overrides.register(yaml.safe_load(text), name=name)


@pytest.fixture
def n() -> Iterator[pypsa.Network]:
    network = build_example()
    assert checks.check(network) == [], "nothing stands out in the example"
    yield network


def texts(n: pypsa.Network) -> list[str]:
    return [found["text"] for found in checks.check(n)]


def test_a_limit_says_what_it_covers(n: pypsa.Network) -> None:
    n.add("GlobalConstraint", "CO2", sense="<=", constant=100.0)
    assert texts(n) == ["CO2 limits nothing: no carrier has a value for co2_emissions."]
    n.c.carriers.static.loc["hydrogen", "co2_emissions"] = 1.0
    n.c.stores.static["carrier"] = "battery"
    assert "no active generator or storage" in texts(n)[0]
    n.c.carriers.static.loc["lignite", "co2_emissions"] = 0.4
    assert texts(n) == []
    assert checks.coverage(n) == [
        {
            "name": "CO2",
            "components": 2,
            "factors": [
                {"carrier": "lignite", "value": 0.4},
                {"carrier": "hydrogen", "value": 1.0},
            ],
        }
    ]


def test_a_limit_for_a_carrier_suggests_the_right_name(n: pypsa.Network) -> None:
    energy = {"type": "operational_limit", "sense": "<=", "constant": 1.0}
    n.add("GlobalConstraint", "cap", carrier_attribute="Lignit", **energy)
    assert texts(n) == [
        "cap limits nothing: no active generator or storage has the carrier 'Lignit'. "
        "Did you mean 'lignite'?"
    ]
    growth = {"type": "tech_capacity_expansion_limit", "sense": "<=", "constant": 1.0}
    n.remove("GlobalConstraint", "cap")
    n.add("GlobalConstraint", "cap", carrier_attribute="lignite", **growth)
    assert "no active component that can expand" in texts(n)[0]
    n.c.generators.static.loc["Berlin lignite", "p_nom_extendable"] = True
    assert texts(n) == []


def test_pypsa_leaves_out_limits_that_it_does_not_know(n: pypsa.Network) -> None:
    n.add("GlobalConstraint", "cap", type="primary_enrgy", sense="<=", constant=1.0)
    assert checks.coverage(n)[0]["components"] == 0
    assert "does not know its type 'primary_enrgy'" in texts(n)[0]
    assert "Did you mean 'primary_energy'?" in texts(n)[0]
    n.c.global_constraints.static["type"] = "co2_atmosphere"
    assert "Did you mean" not in texts(n)[0]
    n.c.carriers.static.loc["gas", "co2_emissions"] = 0.2
    assert texts(n)[0].endswith("it would count co2_emissions of gas.")
    n.c.global_constraints.static["type"] = ""
    assert "it has no type, and" in texts(n)[0]
    n.c.global_constraints.static["type"] = "co2_atmosphere"
    # A custom constraint can do what the type says.
    limit(n, "other", "generator", "generator == 'Cologne lignite'")
    assert len(texts(n)) == 1
    text = LIMIT.format(
        name="own",
        dim="global_constraint",
        where="global_constraints_type == 'co2_atmosphere'",
        total="sum(generators_p, over=[snapshot, generator])",
    ).replace("500", "global_constraints_constant")
    n.optimize.overrides.register(yaml.safe_load(text), name="own")
    assert texts(n) == []


def test_a_limit_for_a_period_that_is_not_there(n: pypsa.Network) -> None:
    kind = {"type": "operational_limit", "sense": "<=", "constant": 1.0}
    n.add("GlobalConstraint", "cap", carrier_attribute="lignite", **kind)
    assert texts(n) == []
    n.c.global_constraints.static["investment_period"] = 2035
    assert texts(n) == [
        "cap stops every run: it is for 2035, but the network has no investment "
        "periods."
    ]
    n.set_investment_periods([2030, 2040])
    assert texts(n) == [
        "cap limits nothing: 2035 is no investment period of the network."
    ]


def test_the_types_of_limits_are_those_of_pypsa() -> None:
    known = {kind for kind, _ in _global_constraints._WEIGHTS.values()}
    assert known | {"flow_based"} == checks.KINDS


def test_a_limit_at_a_bus_counts_only_what_is_there(n: pypsa.Network) -> None:
    n.c.generators.static["p_nom_extendable"] = True
    growth = {"type": "tech_capacity_expansion_limit", "sense": "<=", "constant": 1.0}
    n.add(
        "GlobalConstraint", "cap", carrier_attribute="lignite", bus="Munich", **growth
    )
    assert texts(n) == [
        "cap limits nothing: no active component that can expand at Munich has the "
        "carrier 'lignite'."
    ]
    n.c.global_constraints.static["bus"] = "berlin"
    assert texts(n)[0].endswith("there is no bus 'berlin'. Did you mean 'Berlin'?")
    n.c.global_constraints.static["bus"] = "Berlin"
    assert texts(n) == []
    assert checks.coverage(n)[0]["components"] == 1
    n.c.generators.static.loc["Berlin lignite", "active"] = False
    assert checks.coverage(n)[0]["components"] == 0


def with_store_of_co2(type_: str = "Link") -> pypsa.Network:
    """Gas becomes power, and its CO2 comes to a store that the limit counts."""
    n = pypsa.Network(snapshots=range(2))
    n.add("Carrier", ["gas", "co2"], co2_emissions=[0.0, -1.0])
    n.add("Bus", ["gas", "town", "air"])
    n.add("Generator", "well", bus="gas", carrier="gas", p_nom=100)
    n.add("Load", "town", bus="town", p_set=10)
    n.add("Store", "air", bus="air", carrier="co2", e_nom=1e6)
    rates = (
        {"efficiency": 0.5, "efficiency2": 0.2}
        if type_ == "Link"
        else {"rate0": -1.0, "rate1": 0.5, "rate2": 0.2}
    )
    ends = {"bus0": "gas", "bus1": "town", "bus2": "air"}
    n.add(type_, "plant", p_nom=100, **ends, **rates)
    n.add("GlobalConstraint", "CO2", sense="<=", constant=100.0)
    return n


@pytest.mark.parametrize("type_", ["Link", "Process"])
def test_emissions_that_count_twice(type_: str) -> None:
    n = with_store_of_co2(type_)
    assert texts(n) == []
    n.c.carriers.static.loc["gas", "co2_emissions"] = 0.2
    assert texts(n) == [
        "CO2 counts gas twice: once as a fuel, and once more at air, where links bring "
        "what it emits. Set the value of this fuel to 0."
    ]
    # A plant that brings no CO2 there leaves it to the fuel.
    rate = "efficiency2" if type_ == "Link" else "rate2"
    n.c[type_].static[rate] = 0.0
    assert texts(n) == []


@pytest.fixture
def twice() -> pypsa.Network:
    n = with_store_of_co2()
    n.c.carriers.static.loc["gas", "co2_emissions"] = 0.2
    n.c.buses.static.loc["gas", "carrier"] = "gas"
    assert texts(n)[0].endswith("Set the value of this fuel to 0.")
    return n


@pytest.mark.parametrize(
    ("type_", "values"),
    [
        ("Link", {"bus0": "gas", "bus1": "town"}),
        ("Load", {"bus": "gas"}),
        ("Line", {"bus0": "gas", "bus1": "town", "x": 1.0, "r": 1.0}),
    ],
)
def test_a_fuel_that_counts_twice_only_in_part(
    twice: pypsa.Network, type_: str, values: Any
) -> None:
    twice.add(type_, "other", **values)
    [text] = [each for each in texts(twice) if each.startswith("CO2")]
    assert text == (
        "CO2 counts a part of gas twice: once as a fuel, and once more at air, where "
        "plant brings what comes from it. But other takes gas as well, and brings "
        "nothing there. If that emits anything, let a link bring it to the store "
        "first. Then set the value of gas to 0."
    )
    twice.c[type_].static.loc["other", "active"] = False
    assert "a part of" not in " ".join(texts(twice))


def test_a_fuel_counts_twice_through_a_pipeline(twice: pypsa.Network) -> None:
    twice.add("Bus", "field", carrier="gas")
    twice.c.generators.static["bus"] = "field"
    assert texts(twice) == []
    twice.add("Link", "pipe", bus0="field", bus1="gas", p_nom=100)
    assert texts(twice)[0].endswith("Set the value of this fuel to 0.")


def test_a_pipeline_can_work_in_both_directions(twice: pypsa.Network) -> None:
    twice.add("Bus", "field", carrier="gas")
    twice.add("Link", "pipe", bus0="field", bus1="gas", p_nom=100, p_min_pu=-1)
    assert texts(twice)[0].endswith("Set the value of this fuel to 0.")
    twice.add("Link", "boiler", bus0="field", bus1="town", p_nom=100)
    assert "But boiler takes gas as well" in texts(twice)[0]
    twice.remove("Link", "boiler")
    twice.c.links.static.loc["pipe", ["bus0", "bus1"]] = ["gas", "field"]
    twice.c.generators.static["bus"] = "field"
    assert texts(twice)[0].endswith("Set the value of this fuel to 0.")


def test_co2_can_come_to_the_store_through_another_bus(twice: pypsa.Network) -> None:
    twice.add("Bus", "stack", carrier="co2")
    twice.c.buses.static.loc["air", "carrier"] = "co2"
    twice.c.links.static.loc["plant", "bus2"] = "stack"
    assert texts(twice) == []
    twice.add("Link", "duct", bus0="stack", bus1="air", p_nom=100)
    assert "counts gas twice: once as a fuel, and once more at air" in texts(twice)[0]


def test_a_cyclic_store_counts_if_periods_have_weights(twice: pypsa.Network) -> None:
    stores = twice.c.stores.static
    stores["e_cyclic_per_period"] = True
    assert "twice" in " ".join(texts(twice)), "without periods, PyPSA ignores this"
    twice.set_investment_periods([2030, 2040])
    assert "twice" not in " ".join(texts(twice))
    stores["e_cyclic_per_period"], stores["e_cyclic"] = False, True
    assert "twice" not in " ".join(texts(twice))
    stores["e_initial_per_period"] = True
    assert "twice" in " ".join(texts(twice))
    stores["e_initial_per_period"] = False
    twice.investment_period_weightings["years"] = [10, 20]
    assert "twice" in " ".join(texts(twice))
    twice.investment_period_weightings["years"] = 10
    twice.c.global_constraints.static["investment_period"] = 2030
    assert "twice" in " ".join(texts(twice))


def test_what_a_plant_needs_besides_its_fuel_does_not_count_twice() -> None:
    n = with_store_of_co2()
    n.add("Bus", "power")
    n.add("Carrier", "oil", co2_emissions=0.3)
    n.add("Generator", "engine", bus="power", carrier="oil", p_nom=10)
    n.c.links.static.loc["plant", ["bus3", "efficiency3"]] = ["power", -0.1]
    assert texts(n) == []


@pytest.mark.parametrize(
    ("type_", "name", "attribute", "value"),
    [
        ("Link", "plant", "active", False),
        ("Store", "air", "active", False),
        ("Store", "air", "e_cyclic", True),
        ("Generator", "well", "active", False),
    ],
)
def test_what_is_not_in_use_does_not_count_twice(
    twice: pypsa.Network, type_: str, name: str, attribute: str, value: Any
) -> None:
    twice.c[type_].static.loc[name, attribute] = value
    assert "twice" not in " ".join(texts(twice))


def test_a_constraint_names_what_is_there(n: pypsa.Network) -> None:
    limit(n, "a", "carrier", "carrier == 'Lignite'")
    limit(n, "b", "generator", "generator == 'Cologne lignit'")
    assert texts(n) == [
        "a may have no effect: no generators have the carrier 'Lignite'. "
        "Did you mean 'lignite'?",
        "b may have no effect: there is no generator 'Cologne lignit'. "
        "Did you mean 'Cologne lignite'?",
    ]
    limit(n, "c", "generator", "generator == 'Cologne lignite'")
    limit(n, "d", "carrier", "carrier != 'gas'")
    assert len(texts(n)) == 2


def test_wind_needs_a_profile(n: pypsa.Network) -> None:
    n.add("Generator", "new", bus="Berlin", carrier="Offshore wind", p_nom=100)
    assert re.search("new has no profile.*without wind", texts(n)[0])
    n.c.generators.static.loc["new", "carrier"] = "gas"
    assert texts(n) == []
    n.c.generators.static.loc["new", "carrier"] = "wind"
    n.c.generators.static.loc["new", "p_nom_extendable"] = True
    assert "without a cost or a limit" in texts(n)[0]
    # One number below 1 is a decision, such as a mean over the year.
    n.c.generators.static.loc["new", "p_max_pu"] = 0.3
    assert texts(n) == []


def test_demand_that_nothing_can_reach() -> None:
    n = pypsa.Network(snapshots=pd.date_range("2030-01-01", periods=3, freq="h"))
    n.add("Bus", ["a", "b", "c", "d"])
    n.add("Load", "town", bus="b", p_set=[10.0, 90.0, 20.0])
    n.add("Generator", "plant", bus="a", p_nom=50.0)
    n.add("Line", "a-b", bus0="a", bus1="b", x=0.1, s_nom=60.0)
    found = checks.check(n)
    assert [(f["about"], f["name"]) for f in found] == [("supply", "b")]
    assert "b needs 90 at 2030-01-01T01:00:00, but at most 60" in found[0]["text"]
    # The line is wide enough now, but there is not that much power in the whole grid.
    n.c.lines.static["s_nom"] = 100.0
    assert "The grid of a, b needs 90" in checks.check(n)[0]["text"]
    n.c.generators.static["p_nom_extendable"] = True
    assert checks.check(n) == []
    n.c.generators.static["p_nom_max"] = 80.0
    assert len(checks.check(n)) == 1
    # A store helps, and so may a link to elsewhere.
    m = n.copy()
    m.add("Store", "tank", bus="b", e_nom=10.0)
    assert checks.check(m) == []
    n.add("Link", "c-b", bus0="c", bus1="b", p_nom=1.0)
    assert checks.check(n) == []


def test_a_year_is_checked_in_its_worst_hours() -> None:
    hours = pd.date_range("2030-01-01", periods=8760, freq="h")
    n = pypsa.Network(snapshots=hours)
    n.add("Bus", "a")
    demand = pd.Series(50.0, index=hours)
    demand.iloc[5001] = 200.0
    n.add("Load", "town", bus="a", p_set=demand)
    n.add("Generator", "plant", bus="a", p_nom=100.0)
    assert len(checks.chosen_hours(n)) <= checks.MOST_HOURS
    assert "a needs 200" in checks.check(n)[0]["text"]


def test_scenarios_and_an_empty_network(n: pypsa.Network) -> None:
    here = checks.available(n, n.c.buses.names, n.snapshots)
    assert here[0].tolist() == pytest.approx(
        # At midnight, without the sun. The hydrogen tank can have any size.
        [4800, 2500, 0, 3000, 2500, 2500 + 1000, np.inf]
    )
    n.add("Generator", "new", bus="Berlin", carrier="wind", p_nom=100)
    n.set_scenarios({"low": 0.4, "high": 0.6})
    assert len(texts(n)) == 1
    assert checks.check(pypsa.Network()) == []


def short(**line: Any) -> pypsa.Network:
    """More demand at b than the plant at a can cover."""
    n = pypsa.Network(snapshots=range(2))
    n.add("Bus", ["a", "b"])
    n.add("Load", "town", bus="b", p_set=500.0)
    n.add("Generator", "plant", bus="a", p_nom=50.0)
    n.add("Line", "a-b", bus0="a", bus1="b", x=0.1, **line)
    return n


def test_a_line_without_a_limit_hides_no_shortage() -> None:
    assert "needs 500" in texts(short(s_nom_extendable=True))[0]


def test_the_rating_of_a_line_counts() -> None:
    n = short(s_nom=400.0, s_max_pu=1.3)
    n.c.generators.static["p_nom"] = 600.0
    assert texts(n) == []
    n.c.lines.static["s_max_pu"] = 1.0
    assert "at most 400" in texts(n)[0]
    n.c.lines.dynamic["s_max_pu"] = pd.DataFrame({"a-b": [1.0, 1.3]}, index=n.snapshots)
    assert texts(n) == []


def test_what_takes_power_can_stand_still() -> None:
    n = short(s_nom=1000.0)
    n.c.generators.static["p_nom"] = 600.0
    n.add("Generator", "exports", bus="b", sign=-1.0, p_nom_extendable=True)
    assert texts(n) == []


def test_a_plant_that_is_gone_is_no_help() -> None:
    n = short(s_nom=1000.0)
    n.set_investment_periods([2030, 2040])
    n.c.generators.static[["p_nom", "build_year", "lifetime"]] = [600.0, 2025, 10.0]
    assert "at 2040" in texts(n)[0]
    n.c.generators.static["lifetime"] = 30.0
    assert texts(n) == []


def test_each_scenario_is_checked(n: pypsa.Network) -> None:
    n.set_scenarios({"low": 0.4, "high": 0.6})
    n.c.loads.dynamic["p_set"]["high", "Munich load"] = 90000.0
    n.c.stores.static["e_nom"] = 0.0
    [found] = texts(n)
    assert found.startswith("In high: Munich needs 90,000")


def test_many_plants_are_one_finding(n: pypsa.Network) -> None:
    names = [f"river {i}" for i in range(20)]
    n.add("Generator", names, bus="Berlin", carrier="ror", p_nom=1.0)
    [found] = checks.check(n)
    assert found["names"] == names
    assert "20 generators with the carrier 'ror' (river 0, river 1" in found["text"]
    assert "night" not in found["text"]
    old = n.copy()
    n.add("Generator", "river 20", bus="Berlin", carrier="ror", p_nom=1.0)
    [new] = checks.new_since(old, n)
    assert new.startswith("river 20 has no profile")
    # What the user has fixed is no surprise, and neither is a single snapshot.
    n.c.generators.static["p_set"] = 1.0
    assert checks.check(n) == []
    n.c.generators.static["p_set"] = np.nan
    n.set_snapshots(n.snapshots[:1])
    assert checks.check(n) == []


@pytest.mark.parametrize(
    "carrier",
    ["wind_onshore", "Solar_PV", "offwind-ac", "ror", "Photovoltaik", "tidal", "upv"],
)
def test_names_of_variable_carriers(carrier: str) -> None:
    assert checks.is_variable(carrier)


@pytest.mark.parametrize(
    "carrier",
    [
        *("gas", "mirror", "window heating", "error", "driver", "microwave"),
        *("offshore gas", "Offshore oil", "winding", "Windhoek coal", "river heat"),
    ],
)
def test_other_names(carrier: str) -> None:
    assert not checks.is_variable(carrier)


def lonely(demand: float, snapshots: int = 3) -> pypsa.Network:
    n = pypsa.Network(snapshots=range(snapshots))
    n.add("Bus", "a")
    n.add("Load", "town", bus="a", p_set=demand)
    return n


@pytest.mark.parametrize(
    ("type_", "values"),
    [
        ("Store", {"e_nom": 10.0, "inflow": 60.0}),
        ("Store", {"e_nom": 30.0, "e_min_pu": -1.0, "e_initial": 30.0}),
        ("Store", {"e_nom": 40.0, "sign": 2.0}),
        ("Store", {"e_nom": 99.0, "max_hours": 3.0, "p_max_pu": 2.0}),
        ("StorageUnit", {"p_nom": 30.0, "sign": 2.0}),
        ("Generator", {"p_nom": 50.0, "sign": -1.0, "p_min_pu": -1.0, "p_max_pu": 0}),
    ],
)
def test_all_that_can_give_power_counts(type_: str, values: Any) -> None:
    n = lonely(50.0)
    assert texts(n)
    n.add(type_, "source", bus="a", **values)
    assert texts(n) == []


def test_loads_without_a_bus() -> None:
    n = lonely(50.0)
    n.remove("Bus", "a")
    assert texts(n) == []


def test_two_problems_of_one_constraint_are_two_findings(n: pypsa.Network) -> None:
    where = "generator[carrier] == 'gsa' or generator[carrier] == 'cola'"
    limit(n, "lim", "generator", where)
    alone = list(checks.check_constraints(n))
    assert len(alone) == 2
    assert checks.check(n) == alone


def test_what_changes_in_another_scenario_is_new(n: pypsa.Network) -> None:
    n.set_scenarios({"low": 0.4, "high": 0.6})
    old = n.copy()
    profiles = n.c.generators.dynamic["p_max_pu"]
    n.c.generators.dynamic["p_max_pu"] = profiles.drop(
        columns=[("high", "Hamburg wind")]
    )
    n.c.generators.static.loc[("high", "Hamburg wind"), "p_max_pu"] = 1.0
    [found] = checks.new_since(old, n)
    assert found.startswith("In high: Hamburg wind has no profile")


def test_a_store_that_gives_what_it_charges() -> None:
    n = lonely(50.0)
    n.add("Store", "odd", bus="a", e_nom=500, max_hours=5, p_max_pu=0.1, sign=-1)
    assert texts(n) == []


def test_an_inactive_store_is_no_help() -> None:
    n = lonely(50.0)
    n.add("Store", "off", bus="a", e_nom=99, e_initial=99, inflow=60, active=False)
    assert "at most 0" in texts(n)[0]


def test_a_shortage_is_told_once_for_all_scenarios() -> None:
    n = lonely(50.0)
    n.add("Generator", "plant", bus="a", p_nom=60.0)
    n.set_scenarios({"x": 0.2, "y": 0.4, "z": 0.4})
    ok = n.copy()
    n.c.generators.static.loc[[("y", "plant"), ("z", "plant")], "p_nom"] = 10.0
    assert len(texts(n)) == 1 and texts(n)[0].startswith("In y: ")
    short = n.copy()
    short.c.generators.static["p_nom"] = 10.0
    assert checks.new_since(short, n) == []
    assert len(checks.new_since(ok, n)) == 1


def test_another_wrong_name_in_a_constraint_is_new(n: pypsa.Network) -> None:
    new = n.copy()
    limit(n, "lim", "generator", "generator == 'unit 1'")
    where = "generator == 'unit 1' or generator == 'unit 2'"
    limit(new, "lim", "generator", where)
    [found] = checks.new_since(n, new)
    assert "unit 2" in found


def test_a_known_shortage_is_not_new_with_another_bus() -> None:
    n = lonely(50.0)
    n.add("Bus", "b")
    n.add("Line", "a-b", bus0="a", bus1="b", x=0.1, s_nom=99.0)
    new = n.copy()
    new.add("Bus", "c")
    new.add("Line", "b-c", bus0="b", bus1="c", x=0.1, s_nom=99.0)
    assert texts(n)
    assert checks.new_since(n, new) == []


def test_another_mistake_or_shortage_is_new(n: pypsa.Network) -> None:
    kind = {"type": "operational_limit", "sense": "<=", "constant": 1.0}
    n.add("GlobalConstraint", "cap", carrier_attribute="coal", **kind)
    new = n.copy()
    new.c.global_constraints.static["carrier_attribute"] = "gsa"
    assert "Did you mean 'gas'" in checks.new_since(n, new)[0]

    n = lonely(50.0)
    n.add("Bus", "b")
    n.add("Generator", "plant", bus="b", p_nom=100.0)
    n.add("Line", "a-b", bus0="a", bus1="b", x=0.1, s_nom=5.0)
    n.add("Store", "nothing", bus="a", sign=-1.0)
    assert "a needs 50" in texts(n)[0]
    new = n.copy()
    new.c.lines.static["s_nom"] = 500.0
    new.c.generators.static["p_nom"] = 20.0
    assert "The grid of a, b needs 50" in checks.new_since(n, new)[0]
