from itertools import permutations
from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest

from gridduet.core import parts
from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.results import limits
from gridduet.features.results.explain.marginal import units_of
from gridduet.features.results.explain.wording import when
from gridduet.features.results.facts import facts


def solve(session: Session, n: pypsa.Network, **options: Any) -> pypsa.Network:
    status = n.optimize(solver_name="highs", log_to_console=False, **options)
    assert status == ("ok", "optimal")
    n.model.solver_model = None
    session.replace_network(n, None)
    assert session.results is not None
    return session.results


def mesh() -> pypsa.Network:
    """Three buses in a ring. A full line makes the prices differ at all of them."""
    n = pypsa.Network(snapshots=pd.date_range("2030-01-01", periods=2, freq="h"))
    n.snapshot_weightings.loc[:] = 3.0
    n.add("Bus", ["a", "b", "c"], carrier="AC")
    for bus0, bus1, s_nom in [("a", "b", 500), ("b", "c", 500), ("a", "c", 60)]:
        n.add("Line", f"{bus0}{bus1}", bus0=bus0, bus1=bus1, x=0.1, s_nom=s_nom)
    n.add("Generator", "cheap", bus="a", p_nom=500, marginal_cost=10)
    n.add("Generator", "dear", bus="b", p_nom=500, marginal_cost=50)
    n.add("Load", "town", bus="c", p_set=[50.0, 150.0])
    return n


def texts(found: Any) -> str:
    return " ".join(finding["text"] for finding in found["findings"])


def about(found: Any, name: str, topic: str = "operation") -> str:
    parts = [c for c in found["components"] if (c["name"], c["topic"]) == (name, topic)]
    return texts(parts[0])


def bus(name: str) -> list[dict[str, str]]:
    return [{"type": "Bus", "name": name}]


def test_a_price_is_the_sum_of_what_would_serve_one_more(
    call: Any, session: Session
) -> None:
    solve(session, mesh())
    alone = call("explain_result", components=bus("c"), snapshot=0)["price"]
    assert [(s["name"], s["cost"]) for s in alone["setters"]] == [("cheap", 10)]
    assert "cannot get here" not in texts(alone)

    # Half as much of b's supply as of a's goes over the full line. One more MWh takes
    # two from b, and one less from a, so it costs more than either of them.
    price = call("explain_result", components=bus("c"), snapshot=1)["price"]
    found = {s["name"]: s["change"] for s in price["setters"]}
    assert found == pytest.approx({"dear": 2, "cheap": -1})
    assert price["price"] == pytest.approx(90)
    assert sum(s["amount"] for s in price["setters"]) == pytest.approx(90)
    assert "Cheaper supply from cheap, for 10.00, cannot get here: ac is full" in texts(
        price
    )
    named = [c["name"] for finding in price["findings"] for c in finding["components"]]
    assert "ac" in named


def test_it_predicts_what_a_new_run_does(session: Session) -> None:
    n = mesh()
    results = solve(session, n.copy())
    facts(results)
    answer = units_of(results).at(1).one_more(np.array([0.0, 0.0, 1.0]))
    assert answer is not None
    more = n.copy()
    more.loads_t.p_set.loc[more.snapshots[1], "town"] += 1
    more.optimize(solver_name="highs", log_to_console=False)
    change = (more.generators_t.p - results.generators_t.p).iloc[1]
    assert {m.name: m.change for m in answer.moves} == pytest.approx(change.to_dict())


def test_all_prices_of_the_example_are_explained(call: Any, session: Session) -> None:
    results = solve(session, session.network.copy())
    for t in range(len(results.snapshots)):
        for name, price in results.buses_t.marginal_price.iloc[t].items():
            found = call("explain_result", components=bus(str(name)), snapshot=t)
            setters = found["price"]["setters"]
            assert setters, (t, name)
            total = sum(s["amount"] for s in setters)
            assert total == pytest.approx(price, abs=0.05), (t, name)


def test_curtailment_names_the_full_line(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.add("Bus", ["north", "south"])
    n.add("Line", "way", bus0="north", bus1="south", x=0.1, s_nom=30)
    n.add(
        "Generator",
        "wind",
        bus="north",
        p_nom=100,
        p_max_pu=[1.0, 0.2],
        marginal_cost=1,
    )
    n.add("Generator", "coal", bus="south", p_nom=100, marginal_cost=40)
    n.add("Load", "city", bus="south", p_set=80)
    solve(session, n)
    wind = [{"type": "Generator", "name": "wind"}]
    text = about(call("explain_result", components=wind, snapshot=0), "wind")
    assert "70 MW more would be available" in text
    assert "it could replace coal, for 40.00, but way is full" in text
    text = about(call("explain_result", components=wind, snapshot=1), "wind")
    assert "gives all it can, 20 MW of 100, because no more is available" in text
    text = about(call("explain_result", components=wind), "wind")
    assert "70 MWh are not used, 58.3 % of what was available" in text
    line = [{"type": "Line", "name": "way"}]
    text = about(call("explain_result", components=line, snapshot=0), "way")
    assert "30 of 30 MW go from north to south, so it is full" in text
    assert "would save 39.00 for this hour" in text


def test_storage_says_which_other_times_count(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(3))
    n.add("Bus", "town")
    n.add("Generator", "plant", bus="town", p_nom=200, marginal_cost=[20.0, 60.0, 90.0])
    n.add("Load", "homes", bus="town", p_set=100)
    n.add("Store", "tank", bus="town", e_nom=50)
    solve(session, n)
    tank = [{"type": "Store", "name": "tank"}]
    text = about(call("explain_result", components=tank, snapshot=0), "tank")
    assert "stores 50 MW at a price of 20.00" in text
    assert "gives this energy back at 2, when the price is 90.00" in text
    text = about(call("explain_result", components=tank, snapshot=1), "tank")
    assert "waits, with 50 MWh stored" in text


def test_new_capacity_is_part_of_the_price(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(4))
    n.snapshot_weightings.loc[:] = 2.0
    n.add("Bus", "town")
    n.add("Load", "homes", bus="town", p_set=[50.0, 60.0, 70.0, 100.0])
    for name, cost, capital in [("gas", 30, 100.0), ("oil", 80, 5000.0)]:
        n.add(
            "Generator",
            name,
            bus="town",
            p_nom_extendable=True,
            marginal_cost=cost,
            capital_cost=capital,
        )
    solve(session, n)
    price = call("explain_result", components=bus("town"), snapshot=3)["price"]
    assert price["price"] == pytest.approx(30 + 100 / 2)
    assert "Its own cost is 30.00. The other 50.00 pay for building it" in texts(price)
    chosen = [{"type": "Generator", "name": name} for name in ("gas", "oil")]
    found = call("explain_result", components=chosen)
    text = about(found, "gas", "capacity")
    assert "100 MW are built" in text
    assert "just pays for its capacity of 10,000" in text
    text = about(found, "oil", "capacity")
    assert "1 MW would cost 5,000, but earn only 0 above its operating cost" in text


def test_a_carbon_limit_is_named(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.add("Carrier", ["coal", "gas"], co2_emissions=[1.0, 0.2])
    n.add("Bus", "town")
    n.add("Load", "homes", bus="town", p_set=100)
    n.add("Generator", "coal", bus="town", p_nom=200, marginal_cost=10, carrier="coal")
    n.add("Generator", "gas", bus="town", p_nom=200, marginal_cost=50, carrier="gas")
    n.add(
        "GlobalConstraint",
        "climate",
        type="primary_energy",
        carrier_attribute="co2_emissions",
        sense="<=",
        constant=120,
    )
    solve(session, n)
    price = call("explain_result", components=bus("town"), snapshot=0)["price"]
    assert "The limit climate adds" in texts(price)


def test_other_kinds_of_selection(call: Any, session: Session) -> None:
    solve(session, session.network.copy())
    whole = call("explain_result")
    assert whole["price"]["place"] == "6 AC buses"
    shares = [s["share"] for s in whole["price"]["setters"]]
    assert sum(shares) == pytest.approx(1, abs=0.1)
    storage = [{"type": "Composite", "name": "Hamburg storage"}]
    found = call("explain_result", components=storage)
    assert len({c["name"] for c in found["components"]}) == 3
    lignite = [{"type": "Carrier", "name": "lignite"}]
    found = call("explain_result", components=lignite, snapshot=12)
    assert [c["name"] for c in found["components"]] == [
        "Cologne lignite",
        "Berlin lignite",
    ]
    with pytest.raises(ActionError, match="only 24 snapshots"):
        call("explain_result", snapshot=24)


def test_without_prices_it_says_so(call: Any, session: Session) -> None:
    n = session.network.copy()
    n.generators["committable"] = n.generators.carrier == "lignite"
    solve(session, n)
    unit = [{"type": "Generator", "name": "Cologne lignite"}]
    found = call("explain_result", components=unit, snapshot=0)
    assert found["price"] is None
    assert "no prices" in found["note"]
    assert "runs at" in about(found, "Cologne lignite")


def test_links_and_parts_of_networks(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.set_investment_periods([2030, 2040])
    n.add("Bus", ["power", "heat"], carrier=["AC", "heat"])
    n.add("Load", "homes", bus="heat", p_set=60)
    n.add("Generator", "gas", bus="power", p_nom=100, marginal_cost=30)
    n.add("Generator", "boiler", bus="heat", p_nom=100, marginal_cost=25)
    n.add("Link", "pump", bus0="power", bus1="heat", efficiency=3, p_nom=10)
    n.optimize(solver_name="highs", log_to_console=False, multi_investment_periods=True)
    n.model.solver_model = None
    session.replace_network(n, None)
    call("show_cases", periods=[2040])
    pump = [{"type": "Link", "name": "pump"}]
    found = call("explain_result", components=pump, snapshot=0)
    assert "gives all it can, 10 MW" in about(found, "pump")
    assert "earns 45.00 from power to heat" in about(found, "pump")
    assert found["price"]["place"] == "heat"
    assert [s["name"] for s in found["price"]["setters"]] == ["boiler"]


UNITS: dict[str, dict[str, Any]] = {
    "coal": {"bus": "a", "p_nom": 200, "marginal_cost": 10, "carrier": "coal"},
    "gas": {"bus": "a", "p_nom": 200, "marginal_cost": 50, "carrier": "gas"},
    "clean": {"bus": "a", "p_nom": 200, "marginal_cost": 200},
    "solar": {
        "bus": "a",
        "p_nom_extendable": True,
        "capital_cost": 100,
        "marginal_cost": 1,
        "p_max_pu": [0.0, 0.5, 1.0],
    },
}


@pytest.mark.parametrize("order", permutations(UNITS))
def test_the_order_of_units_does_not_matter(session: Session, order: Any) -> None:
    """Coal waits because of the limit, and new solar is worth the price at noon. Still,
    neither of them sets the price where a unit runs that costs just as much."""
    n = pypsa.Network(snapshots=range(3))
    n.add("Carrier", ["coal", "gas"], co2_emissions=[1.0, 0.2])
    n.add("Bus", ["a", "b"])
    n.add("Generator", "dear", bus="b", p_nom=200, marginal_cost=300)
    for name in order:
        n.add("Generator", name, **UNITS[name])
    line = {"s_nom_extendable": True, "capital_cost": 10_000, "x": 0.1}
    n.add("Line", "ab", bus0="a", bus1="b", **line)
    n.add("Load", ["town", "farm"], bus=["a", "b"], p_set=[100.0, 5.0])
    limit = {"type": "primary_energy", "carrier_attribute": "co2_emissions"}
    n.add("GlobalConstraint", "climate", sense="<=", constant=15, **limit)
    results = solve(session, n)
    facts(results)
    setters = []
    for t in range(3):
        answer = units_of(results).at(t).one_more(np.array([1.0, 0.0]))
        assert answer is not None
        assert answer.cost == pytest.approx(results.buses_t.marginal_price["a"].iloc[t])
        setters.append([move.name for move in answer.moves])
    assert setters[0] == ["clean"]
    answer = units_of(results).at(0).one_more(np.array([0.0, 1.0]))
    assert answer is not None
    assert [move.name for move in answer.moves] == ["dear"]


def test_a_link_in_reverse_and_a_fixed_schedule(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(1))
    n.add("Bus", ["a", "b"])
    n.add("Generator", "cheap", bus="b", p_nom=100, marginal_cost=10)
    n.add("Generator", "dear", bus="a", p_nom=100, marginal_cost=60)
    n.add("Generator", "fixed", bus="a", p_nom=100, marginal_cost=5, p_set=[7.0])
    n.add("Link", "cable", bus0="a", bus1="b", p_nom=30, p_min_pu=-1)
    n.add("Load", "town", bus="a", p_set=50.0)
    solve(session, n)
    refs = [{"type": "Link", "name": "cable"}, {"type": "Generator", "name": "fixed"}]
    found = call("explain_result", components=refs, snapshot=0)
    text = about(found, "cable")
    assert "runs in reverse at its limit, 30 MW" in text
    assert "earns 50.00 from b to a" in text
    assert "7 MW, as its input p_set says" in about(found, "fixed")


def test_the_value_of_a_line_in_one_period(call: Any, session: Session) -> None:
    n = pypsa.Network()
    periods = pd.MultiIndex.from_product([[2030, 2040], [0]])
    n.set_snapshots(periods)
    n.investment_periods = [2030, 2040]
    n.investment_period_weightings.loc[:, "objective"] = 10.0
    n.add("Bus", ["a", "b"])
    n.add("Generator", "cheap", bus="a", p_nom=100, marginal_cost=10)
    n.add("Generator", "dear", bus="b", p_nom=100, marginal_cost=50)
    n.add("Line", "ab", bus0="a", bus1="b", x=0.1, s_nom=30)
    n.add("Load", "town", bus="b", p_set=60.0)
    n.optimize(multi_investment_periods=True, log_to_console=False)
    n.model.solver_model = None
    session.replace_network(n, None)
    line = [{"type": "Line", "name": "ab"}]
    found = call("explain_result", components=line, snapshot=0)
    assert "would save 40.00" in about(found, "ab")


def test_an_unknown_energy_carrier_is_an_error(call: Any, session: Session) -> None:
    solve(session, mesh())
    with pytest.raises(ActionError, match="nonsense"):
        call("explain_result", bus_carrier="nonsense")


def test_power_and_prices_have_their_own_hours(call: Any, session: Session) -> None:
    """As in the statistics, where these columns differ."""
    n = pypsa.Network(snapshots=range(2))
    n.snapshot_weightings["objective"] = [1.0, 9.0]
    n.add("Bus", "b", carrier="AC")
    n.add("Load", "l", bus="b", p_set=[100.0, 50.0])
    n.add("Generator", "g", bus="b", p_nom=100, marginal_cost=10)
    use = solve(session, n).statistics.capacity_factor(components="Generator").iloc[0]
    assert use == pytest.approx(0.75)
    found = call("explain_result", components=[{"type": "Generator", "name": "g"}])
    assert "uses 75 % of its capacity" in about(found, "g")


def test_times_have_their_year_if_there_are_several() -> None:
    hours = pd.date_range("2030-01-01", periods=3, freq="h")
    years = pd.date_range("1950-01-01", periods=3, freq="YS")
    assert when(hours, 1) == "01-01 01:00"
    assert when(years, 1) == "1951-01-01 00:00"
    periods = pd.MultiIndex.from_product([[2030, 2040], hours])
    assert when(periods, 4) == "2040 01-01 01:00"


def test_a_limit_has_a_price(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.set_investment_periods([2030, 2040])
    n.investment_period_weightings["objective"] = [10.0, 5.0]
    n.investment_period_weightings["years"] = 10
    n.add("Carrier", ["coal", "gas"], co2_emissions=[1.0, 0.2])
    n.add("Bus", "town")
    n.add("Load", "homes", bus="town", p_set=100)
    n.add("Generator", "coal", bus="town", p_nom=200, marginal_cost=10, carrier="coal")
    n.add("Generator", "gas", bus="town", p_nom=200, marginal_cost=50, carrier="gas")
    for year, amount in ((2030, 10_000), (2040, 1200)):
        name, about = f"climate {year}", {"investment_period": year}
        n.add("GlobalConstraint", name, sense="<=", constant=amount, **about)
    solve(session, n, multi_investment_periods=True)
    # Gas instead of coal costs 40 more and saves 0.8 t, in the money of each period.
    asked = {"metric": "limit_price", "cases": {"periods": [2030, 2040]}}
    found = call("get_analysis", group_by="name", **asked)
    prices = {(g["key"], g["case"]): g["total"] for g in found["groups"]}
    assert found["unit"] == "per t"
    assert prices["climate 2030", "2030"] == 0
    assert prices["climate 2040", "2040"] == pytest.approx(50)
    assert prices["climate 2030", "2040"] is None
    by_year = call("get_analysis", group_by="period", **asked)["groups"]
    assert [g["total"] for g in by_year] == pytest.approx([0, 50])
    # Both limits count in all periods together, and their mean says nothing.
    both = {"metric": "limit_price", "cases": {"total": True}}
    found = call("get_analysis", group_by="type", **both)
    assert found["totals"] == [g["total"] for g in found["groups"]] == [None]
    assert "Group by component" in found["notes"][-1]
    # Nor is it subtracted from another price.
    both["cases"] |= {"periods": [2040], "difference": "period"}
    found = call("get_analysis", group_by="type", **both)
    assert {g["total"] for g in found["groups"]} == {None}
    only = call("get_analysis", group_by="name", limit=1, metric="limit_price")
    assert only["groups"][-1]["total"] is None or only["left_out"] == 0

    limits = [
        {"type": "GlobalConstraint", "name": f"climate {y}"} for y in (2030, 2040)
    ]
    call("show_cases", periods=[2040])
    found = call("explain_result", components=limits)
    assert found["price"] is None
    text = texts(found["components"][1])
    assert "One t less would cost 50.00" in text
    call("show_cases", periods=[2030])
    text = texts(call("explain_result", components=limits[:1])["components"][0])
    assert "does not bind" in text


def with_limits(session: Session, **options: Any) -> pypsa.Network:
    """Gas costs 0.04 more than coal and saves 0.8 t. Biomass must give 10 MWh."""
    n = pypsa.Network(snapshots=range(2))
    n.add("Carrier", ["coal", "gas", "biomass"], co2_emissions=[1.0, 0.2, 0.0])
    n.add("Bus", "town")
    n.add("Load", "homes", bus="town", p_set=100)
    for name, cost in (("coal", 0.01), ("gas", 0.05), ("biomass", 0.09)):
        about = {"p_nom": 200, "marginal_cost": cost, "carrier": name}
        n.add("Generator", name, bus="town", **about, **options)
    n.add("GlobalConstraint", "co2", sense="<=", constant=100)
    about = {"type": "operational_limit", "carrier_attribute": "biomass"}
    n.add("GlobalConstraint", "biomin", sense=">=", constant=10, **about)
    return solve(session, n)


def test_a_small_price_is_a_price_and_carbon_comes_first(
    call: Any, session: Session
) -> None:
    with_limits(session)
    co2, biomin = ([{"type": "GlobalConstraint", "name": x}] for x in ("co2", "biomin"))
    found = call("get_analysis", metric="limit_price", group_by="name")
    assert [g["key"] for g in found["groups"]] == ["co2"]
    assert (found["unit"], found["other_units"]) == ("per t", ["MWh"])
    assert found["total"] == pytest.approx(0.05)
    text = texts(call("explain_result", components=co2)["components"][0])
    assert "One t less would cost 0.050" in text
    # A selected limit shows its own price, also in the view.
    asked = {"metric": "limit_price", "components": biomin}
    found = call("get_analysis", group_by="name", **asked)
    assert [g["key"] for g in found["groups"]] == ["biomin"]
    assert found["unit"] == "per MWh"
    call("show_statistics", **asked)
    with pytest.raises(ActionError, match="no place"):
        call("show_statistics", chart="map", **asked)


def test_a_run_without_prices_has_none_of_limits(call: Any, session: Session) -> None:
    with_limits(session, committable=True)
    found = call("get_analysis", metric="limit_price", group_by="name")
    assert found["groups"] == []
    chosen = [{"type": "GlobalConstraint", "name": "co2"}]
    text = texts(call("explain_result", components=chosen)["components"][0])
    assert text == "The run has no price of the limit co2."


def test_only_energy_counts_the_years_of_a_period() -> None:
    n = pypsa.Network(snapshots=range(2))
    n.set_investment_periods([2030])
    n.investment_period_weightings["years"] = 10
    kinds = {
        "energy": ("primary_energy", "co2_emissions", "t"),
        "pipes": ("tech_capacity_expansion_limit", "CO2 pipeline", "MW"),
        "level": ("co2_atmosphere", "", "t"),
    }
    for name, (type_, attribute, _) in kinds.items():
        about = {"type": type_, "carrier_attribute": attribute, "mu": -5.0}
        n.add("GlobalConstraint", name, sense="<=", constant=1, **about)
    part = parts.period_results(n, 2030)
    assert limits.prices(part).to_dict() == {"energy": 50, "pipes": 5, "level": 5}
    units = {
        name: limits.unit_of(part, row) for name, row in limits.limits(n).iterrows()
    }
    assert units == {name: unit for name, (_, _, unit) in kinds.items()}
