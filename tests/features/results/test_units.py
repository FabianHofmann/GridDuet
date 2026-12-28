"""A network with carbon counts energy in MWh and carbon in tonnes."""

from typing import Any

import pypsa
import pytest

from gridduet.core.session import Session
from gridduet.features.results import units

ALL = {"metric": "energy_balance", "group_by": "bus_carrier"}


@pytest.fixture
def carbon(call: Any, session: Session) -> Any:
    n = pypsa.Network(snapshots=range(2))
    n.add("Bus", "town", carrier="AC", unit="MWh_el")
    n.add("Bus", "gas", carrier="gas")
    n.add("Bus", "air", carrier="co2", unit="t_co2")
    n.add("Load", "homes", bus="town", p_set=10.0)
    n.add("Load", "cement", bus="air", carrier="process", p_set=-3.0)
    n.add("Generator", "well", bus="gas", p_nom=100.0, marginal_cost=20.0)
    n.add(
        "Link",
        "plant",
        bus0="gas",
        bus1="town",
        bus2="air",
        carrier="plant",
        p_nom=100.0,
        efficiency=0.5,
        efficiency2=0.2,
    )
    n.add("Generator", "tax", bus="air", p_nom=100, p_max_pu=0, p_min_pu=-1)
    n.c.generators.static.loc["tax", "marginal_cost"] = -50.0
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    assert session.run is not None and session.run.status == "solved"
    return call


@pytest.mark.parametrize(
    ("given", "amount", "rate"),
    [
        ("", "MWh", "MW"),
        ("None", "MWh", "MW"),
        (None, "MWh", "MW"),
        ("MWh_LHV", "MWh", "MW"),
        ("MW", "MWh", "MW"),
        ("t_co2", "t", "t/h"),
        ("t/h", "t", "t/h"),
        ("GWh", "GWh", "GW"),
        ("GWth", "GWh", "GW"),
        ("MWhel", "MWh", "MW"),
        ("mwh", "MWh", "MW"),
        ("MWh/a", "MWh", "MW"),
        ("-", "MWh", "MW"),
        ("t/a", "t", "t/h"),
        ("kg", "kg", "kg/h"),
    ],
)
def test_a_unit_has_an_amount_and_a_rate(given: Any, amount: str, rate: str) -> None:
    assert units.amount(given) == amount
    assert units.rate(amount) == rate


def test_only_the_same_unit_is_added_up(carbon: Any) -> None:
    found = carbon("get_analysis", metric="supply", group_by="name")
    assert (found["unit"], found["other_units"]) == ("MWh", ["t"])
    # 10 MW for two hours need 20 MW of gas. The carbon of the plant is not in it.
    values = {group["key"]: group["total"] for group in found["groups"]}
    assert values == pytest.approx({"well": 40, "plant": 20})
    behind = carbon(
        "find_result_components", metric="supply", groups={"name": ["cement"]}
    )
    assert behind == []


def test_carbon_is_in_tonnes(carbon: Any) -> None:
    where = {"bus_carrier": ["co2"]}
    found = carbon("get_analysis", metric="supply", group_by="name", where=where)
    assert (found["unit"], found["other_units"]) == ("t", [])
    values = {group["key"]: group["total"] for group in found["groups"]}
    assert values == pytest.approx({"plant": 8, "cement": 6})
    units_of = {
        metric: carbon("get_analysis", metric=metric, where=where)["unit"]
        for metric in ("price", "capacity", "revenue")
    }
    assert units_of == {"price": "per t", "capacity": "t/h", "revenue": ""}
    series = carbon("get_analysis_over_time", metric="supply", where=where)
    assert series["unit"] == "t/h"


def test_inputs_have_units_as_well(carbon: Any) -> None:
    found = carbon("get_analysis", metric="demand", group_by="name")
    assert (found["unit"], found["other_units"]) == ("MWh", ["t"])
    where = {"bus_carrier": ["co2"]}
    assert carbon("get_analysis", metric="demand", where=where)["unit"] == "t"


def test_the_overview_says_what_it_counts(carbon: Any) -> None:
    found = carbon("get_statistics")
    rows = {(row["type"], row["carrier"]): row for row in found["carriers"]}
    assert rows["Load", "process"]["unit"] == "t"
    plant = rows["Link", "plant"]
    assert (plant["unit"], plant["capacity_unit"]) == ("MWh", "MW")
    assert plant["supplied"] == pytest.approx(20)
    assert plant["other_units"] == ["t"]
    assert rows["Load", "process"]["other_units"] == []
    prices = {price["bus_carrier"]: price["unit"] for price in found["prices"]}
    assert prices == {"AC": "MWh", "gas": "MWh", "co2": "t"}
    dispatch = carbon("get_dispatch", bus_carrier="co2")
    assert (dispatch["unit"], dispatch["price_unit"]) == ("t/h", "per t")
    air = carbon("get_statistics", components=[{"type": "Bus", "name": "air"}])
    assert {row["unit"] for row in air["carriers"]} == {"t"}


def test_tables_and_series_say_the_unit(carbon: Any) -> None:
    tables = {table["type"]: table for table in carbon("get_results")["tables"]}
    price = next(c for c in tables["Bus"]["columns"] if c["unit_key"])
    assert price["unit"] == ""
    buses = {row["name"]: row[price["unit_key"]] for row in tables["Bus"]["rows"]}
    assert buses["town"] == buses["gas"] != buses["air"]
    assert "MWh" not in buses["air"]
    assert all(column["unit_key"] is None for column in tables["Link"]["columns"])
    capacity = next(c for c in tables["Generator"]["columns"] if c["key"] == "capacity")
    sized = {r["name"]: r[capacity["unit_key"]] for r in tables["Generator"]["rows"]}
    assert (sized["well"], sized["tax"]) == ("MW", "t/h")
    plant = carbon("get_results", type="Link", name="plant")["series"]
    assert (plant["p1"]["unit"], plant["p2"]["unit"]) == ("MW", "t/h")
    air = carbon("get_results", type="Bus", name="air")["series"]
    assert "t" in air["marginal_price"]["unit"]
    assert "MWh" not in air["marginal_price"]["unit"]


def test_one_kind_of_bus_may_have_several_units(carbon: Any, session: Session) -> None:
    n = session.network
    n.c.buses.static.loc["air", "carrier"] = "AC"
    session.replace_network(n, None)
    carbon("optimize")
    carbon.wait_for_run()
    found = carbon("get_dispatch", bus_carrier="AC")
    assert (found["unit"], found["other_units"]) == ("MW", ["t"])
    assert found["mean_demand"] == pytest.approx(10)
    # The price of carbon, 50 per t, is not in the price of energy.
    prices = {p["bus_carrier"]: p for p in carbon("get_statistics")["prices"]}
    assert prices["AC"]["unit"] == "MWh"
    assert found["mean_price"] == pytest.approx(prices["AC"]["price"])


def test_the_prices_that_matter_most_come_first(carbon: Any) -> None:
    prices = {p["bus_carrier"]: p["price"] for p in carbon("get_statistics")["prices"]}
    # Gas is 20 MWh at 20, power is 10 MWh at 60, and carbon is 7 t at -50.
    assert prices == pytest.approx({"AC": 60, "gas": 20, "co2": -50})
    assert list(prices) == ["AC", "gas", "co2"]


def test_a_snapshot_says_the_units(carbon: Any) -> None:
    state = carbon("get_snapshot", index=0)
    assert {bus["name"]: bus["unit"] for bus in state["buses"]}["air"] == "t"
    assert {branch["unit"] for branch in state["branches"]} == {"MW"}
