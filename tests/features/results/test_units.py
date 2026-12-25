"""A network with carbon counts energy in MWh and carbon in tonnes."""

from typing import Any

import pypsa
import pytest

from pypsa_gui.core.session import Session
from pypsa_gui.features.results import units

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
    prices = {price["bus_carrier"]: price["unit"] for price in found["prices"]}
    assert prices == {"AC": "MWh", "gas": "MWh", "co2": "t"}
    dispatch = carbon("get_dispatch", bus_carrier="co2")
    assert (dispatch["unit"], dispatch["price_unit"]) == ("t/h", "per t")
    air = carbon("get_statistics", components=[{"type": "Bus", "name": "air"}])
    assert {row["unit"] for row in air["carriers"]} == {"t"}


def test_tables_and_series_say_the_unit(carbon: Any) -> None:
    tables = {table["type"]: table for table in carbon("get_results")["tables"]}
    buses = {row["name"]: row["unit"] for row in tables["Bus"]["rows"]}
    assert buses == {"town": "MWh", "gas": "MWh", "air": "t"}
    assert all(column["key"] != "unit" for column in tables["Link"]["columns"])
    plant = carbon("get_results", type="Link", name="plant")["series"]
    assert (plant["p1"]["unit"], plant["p2"]["unit"]) == ("MW", "t/h")
    air = carbon("get_results", type="Bus", name="air")["series"]
    assert "t" in air["marginal_price"]["unit"]
    assert "MWh" not in air["marginal_price"]["unit"]
