from typing import Any

import pypsa
import pytest

from gridduet.core.session import Session

LIMIT = """
constraints:
  {name}:
    description: at most this
    dims: [scenario, generator, snapshot]
    where: {where}
    expression: generators_p <= {most}
"""


@pytest.fixture
def limited(call: Any, session: Session) -> Any:
    limit = {"sense": "<=", "constant": 20000}
    carriers = [
        {"type": "Carrier", "name": "lignite", "values": {"co2_emissions": 0.4}}
    ]
    call("update_components", components=carriers)
    made = call(
        "create_components",
        components=[
            {"type": "GlobalConstraint", "name": "CO2", "values": limit},
            {
                "type": "GlobalConstraint",
                "name": "Oil",
                "values": {
                    **limit,
                    "type": "operational_limit",
                    "carrier_attribute": "oil",
                },
            },
        ],
    )
    assert made["notes"] == [
        "Oil limits nothing: no active generator or storage has the carrier 'oil'."
    ]
    for name, plant, most in (("typo", "Colone", 1), ("cap", "Cologne lignite", 1500)):
        definition = LIMIT.format(name=name, where=f"generator == '{plant}'", most=most)
        found = call("set_override", name=name, definition=definition)
        assert bool(found["findings"]) == (name == "typo")
    call("optimize")
    call.wait_for_run()
    return call


def test_a_run_says_how_much_of_each_limit_was_used(
    limited: Any, session: Session, tmp_path: Any
) -> None:
    assert session.run is not None
    assert session.run.message.endswith("No effect: Oil, typo")
    found = limited("check_network")
    by_name = {outcome["name"]: outcome for outcome in found["outcomes"]}
    n = session.solved
    assert n is not None
    lignite = n.generators_t.p[["Berlin lignite", "Cologne lignite"]]
    assert by_name["CO2"]["used"] == pytest.approx(0.4 * lignite.sum().sum())
    assert by_name["CO2"]["allowed"] == 20000 and by_name["CO2"]["places"] == 1
    assert by_name["Oil"]["places"] == by_name["typo"]["places"] == 0
    cap = by_name["cap"]
    assert (cap["places"], cap["allowed"], cap["sense"]) == (24, 1500, "<=")
    assert cap["at"].startswith("Cologne lignite, 2030-06-01T")
    assert cap["used"] == pytest.approx(lignite["Cologne lignite"].max())
    assert not found["outdated"]

    # They stay with the results, also in a file.
    limited("save_network", path="limited.nc")
    limited("load_network", path="limited.nc")
    again = limited("check_network")
    assert again["outcomes"] == found["outcomes"] and not again["outdated"]
    limited("change_many", type="Load", attribute="p_set", change="multiply", value=0.9)
    assert limited("check_network")["outdated"]


def test_storage_that_starts_full_does_not_distort_a_limit(
    call: Any, session: Session
) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.add("Carrier", "oil", co2_emissions=2.0)
    n.add("Bus", "a")
    n.add("Load", "town", bus="a", p_set=10.0)
    n.add("Store", "tank", bus="a", carrier="oil", e_nom=100.0, e_initial=50.0)
    n.add("Generator", "gas", bus="a", p_nom=5.0, marginal_cost=9.0)
    n.add("GlobalConstraint", "CO2", sense="<=", constant=60.0)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    [found] = call("check_network")["outcomes"]
    # 20 MWh leave the tank.
    assert (found["used"], found["allowed"]) == pytest.approx((40.0, 60.0))


def test_the_agent_hears_that_emissions_count_twice(call: Any) -> None:
    call("new_network", hours=2)
    store = {"type": "Store", "name": "air", "values": {"bus": "air", "carrier": "co2"}}
    ends = {"bus0": "gas", "bus1": "town", "bus2": "air", "efficiency2": 0.2}
    limit = {"sense": "<=", "constant": 10}
    well = {"bus": "gas", "carrier": "gas", "p_nom": 9}
    factors = {"gas": 0.2, "co2": -1.0}
    created = call(
        "create_components",
        components=[
            *(
                {"type": "Carrier", "name": name, "values": {"co2_emissions": value}}
                for name, value in factors.items()
            ),
            *({"type": "Bus", "name": name} for name in ("gas", "town", "air")),
            store,
            {"type": "Generator", "name": "well", "values": well},
            {"type": "Link", "name": "plant", "values": ends},
            {"type": "GlobalConstraint", "name": "CO2", "values": limit},
        ],
    )
    [note] = created["notes"]
    assert note.startswith("CO2 counts gas twice")
    assert note in [each["text"] for each in call("check_network")["findings"]]


def test_a_limit_can_differ_between_scenarios(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.add("Carrier", "gas", co2_emissions=1.0)
    n.add("Bus", "a")
    n.add("Load", "town", bus="a", p_set=50.0)
    n.add("Generator", "gas", bus="a", carrier="gas", p_nom=99.0, marginal_cost=9.0)
    n.add("Generator", "sun", bus="a", p_nom=99.0, marginal_cost=90.0)
    n.add("GlobalConstraint", "CO2", sense="<", constant=400.0)
    n.set_scenarios({"lo": 0.5, "hi": 0.5})
    n.c.global_constraints.static.loc[("hi", "CO2"), "constant"] = 40.0
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    [found] = call("check_network")["outcomes"]
    assert (found["used"], found["allowed"]) == pytest.approx((40.0, 40.0))
    assert "hi" in found["at"]
