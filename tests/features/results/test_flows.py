"""The energy flows of a Sankey diagram."""

from typing import Any

import pandas as pd
import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session


@pytest.fixture
def solved(call: Any, session: Session) -> Any:
    """20 MWh of power from gas and 100 of wind give power, hydrogen and heat."""
    n = pypsa.Network(snapshots=pd.date_range("2030-01-01", periods=2, freq="h"))
    for carrier in ("AC", "gas", "H2", "heat"):
        n.add("Carrier", carrier)
        n.add("Bus", carrier, carrier=carrier)
    n.add("Carrier", ["wind", "electrolysis", "heat pump", "battery"])
    n.add("Carrier", "co2", unit="t")
    n.add("Generator", "gas", bus="gas", carrier="gas", p_nom=1000, marginal_cost=50)
    wind = pd.Series([80.0, 20.0], n.snapshots)
    n.add("Generator", "wind", bus="AC", carrier="wind", p_nom=1, p_max_pu=wind)
    n.add(
        "Link", "plant", bus0="gas", bus1="AC", carrier="gas", p_nom=999, efficiency=0.5
    )
    links = {"electrolysis": ("H2", 0.8), "heat pump": ("heat", 3.0)}
    for name, (bus, efficiency) in links.items():
        about = {"bus0": "AC", "bus1": bus, "efficiency": efficiency}
        n.add("Link", name, carrier=name, p_nom=999, **about)
    n.add("StorageUnit", "battery", bus="AC", carrier="battery", p_nom=99, max_hours=9)
    n.add("Load", "town", bus="AC", p_set=30.0)
    n.add("Load", "factory", bus="H2", p_set=16.0)
    n.add("Load", "homes", bus="heat", p_set=30.0)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    return call


def flows(found: Any) -> dict[tuple[str, str], float]:
    labels = {node["key"]: node["label"] for node in found["nodes"]}
    return {
        (labels[one["source"]], labels[one["target"]]): round(one["value"], 3)
        for one in found["links"]
    }


def test_energy_flows_from_sources_to_uses(solved: Any) -> None:
    found = solved("get_energy_flows")
    # The battery moves 20 MWh, which cancels out, and loses nothing.
    assert flows(found) == {
        ("wind", "AC"): 100,
        ("gas (Generator)", "gas"): 40,
        ("gas", "gas (Link)"): 40,
        ("gas (Link)", "AC"): 20,
        ("gas (Link)", "Losses"): 20,
        ("AC", "Demand"): 60,
        ("AC", "electrolysis"): 40,
        ("electrolysis", "H2"): 32,
        ("electrolysis", "Losses"): 8,
        ("AC", "heat pump"): 20,
        ("From the surroundings", "heat pump"): 40,
        ("heat pump", "heat"): 60,
        ("H2", "Demand"): 32,
        ("heat", "Demand"): 60,
    }
    assert found["unit"] == "MWh"
    nodes = {node["label"]: node for node in found["nodes"]}
    assert nodes["AC"]["value"] == pytest.approx(120)
    # A node finds its components.
    groups = nodes["gas (Link)"]["groups"]
    assert solved("find_result_components", groups=groups, metric="energy_balance") == [
        {"type": "Link", "name": "plant"}
    ]


def test_a_filter_is_no_loss(solved: Any) -> None:
    only = flows(solved("get_energy_flows", where={"bus_carrier": ["H2"]}))
    assert only == {("electrolysis", "H2"): 32, ("H2", "Demand"): 32}


def test_small_ones_are_summed_up(solved: Any) -> None:
    found = solved("get_energy_flows", most=2)
    assert found["left_out"] > 1
    every = flows(found)
    assert ("Other converters", "Losses") in every
    assert ("gas (Generator)", "gas") in every or ("Other sources", "gas") in every
    # What goes in and out of each energy carrier stays equal.
    for carrier in ("AC", "H2", "heat", "gas"):
        into = sum(v for (_, target), v in every.items() if target == carrier)
        out = sum(v for (source, _), v in every.items() if source == carrier)
        assert into == pytest.approx(out)


def test_what_it_cannot_show(solved: Any) -> None:
    solved("show_statistics", metric="energy_balance", chart="sankey")
    with pytest.raises(ActionError, match="only for energy_balance"):
        solved("show_statistics", metric="supply", chart="sankey")
    with pytest.raises(ActionError, match="cannot be grouped by bus_carrier"):
        solved("get_energy_flows", group_by="bus_carrier")


def test_a_report_keeps_the_flows_of_another_network(solved: Any) -> None:
    solved("duplicate_network", last_run=True)
    state = solved("get_state")
    own = state["network"]["id"]
    first = next(each["id"] for each in state["networks"] if each["id"] != own)
    block = {"kind": "chart", "metric": "energy_balance", "chart": "sankey"}
    live = solved("edit_report", add=[block])["blocks"][-1]
    assert live["kept_chart"] is None
    other = block | {"id": "other", "cases": {"networks": [first]}}
    solved("edit_report", add=[other])
    kept = solved("get_report", numbers_of="other")["numbers"]
    assert flows(kept["flows"])[("wind", "AC")] == 100


def test_what_a_group_generates_is_no_gain(solved: Any) -> None:
    """The group has wind, a converter that loses energy and a heat pump."""
    found = flows(solved("get_energy_flows", group_by="type"))
    assert found["Link", "Losses"] == 28
    assert found["From the surroundings", "Link"] == 40
    found = flows(solved("get_energy_flows", group_by="new_or_existing"))
    assert found["Existing", "Losses"] == 28
    assert found["From the surroundings", "Existing"] == 40


HUB = """
name: hub
description: wind that gives power or hydrogen
parameters: {power: null, hydrogen: null, air: null}
components:
  Bus:
    inside: {carrier: AC}
  Generator:
    wind: {bus: "@inside", carrier: wind, p_nom: 50, marginal_cost: 1}
  Link:
    wire: {bus0: "@inside", bus1: $power, carrier: wire, p_nom: 99}
    cell: {bus0: "@inside", bus1: $hydrogen, bus2: $air, carrier: cell, p_nom: 99,
           efficiency: 0.5, efficiency2: 0.1}
"""


def test_a_composite_loses_what_it_converts(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=[0])
    for carrier in ("AC", "H2"):
        n.add("Carrier", carrier)
        n.add("Bus", carrier, carrier=carrier)
    # An end in tonnes changes nothing.
    n.add("Carrier", "co2")
    n.add("Bus", "air", carrier="co2", unit="t_co2")
    n.add("Store", "air", bus="air", e_nom=999)
    n.add("Load", "town", bus="AC", p_set=10)
    n.add("Load", "factory", bus="H2", p_set=20)
    session.replace_network(n, None)
    call("define_composite", definition=HUB)
    call(
        "edit_composite",
        type="hub",
        name="hub 1",
        values={"power": "AC", "hydrogen": "H2", "air": "air"},
    )
    call("optimize")
    call.wait_for_run()
    found = flows(call("get_energy_flows", group_by="composite"))
    assert found["hub 1", "AC"] == 10
    assert found["hub 1", "H2"] == 20
    assert found["hub 1", "Losses"] == 20
    assert not any("From the surroundings" in pair for pair in found)
    some = {"composite_type": ["hub"]}
    assert flows(call("get_energy_flows", group_by="composite", where=some)) == found
    # A part of the composite says nothing about what the whole loses.
    some = {"bus_carrier": ["AC"]}
    some_flows = flows(call("get_energy_flows", group_by="composite", where=some))
    assert some_flows == {("hub 1", "AC"): 10}


def test_emissions_are_no_lost_energy(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=[0])
    for carrier, unit in {"gas": "MWh", "AC": "MWh", "emissions": "t_co2"}.items():
        n.add("Carrier", carrier)
        n.add("Bus", carrier, carrier=carrier, unit=unit)
    n.add("Generator", "supply", bus="gas", p_nom=100, marginal_cost=1)
    about = {"bus2": "emissions", "efficiency": 0.5, "efficiency2": 0.2, "p_nom": 100}
    n.add("Link", "plant", bus0="gas", bus1="AC", carrier="plant", **about)
    n.add("Store", "air", bus="emissions", e_nom=999)
    n.add("Load", "town", bus="AC", p_set=20)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    found = call("get_energy_flows")
    assert flows(found)["plant", "Losses"] == 20
    assert not any("another unit" in note for note in found["notes"])


def test_other_units(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=[0])
    units = {"AC": "MWh", "heat": "MWh", "H2": "t_h2", "process": "t", "stored": "t"}
    for carrier, unit in (units | {"co2": "t"}).items():
        n.add("Carrier", carrier)
        n.add("Bus", carrier, carrier=carrier, unit=unit)
    n.add("Generator", "wind", bus="AC", p_nom=100, marginal_cost=1)
    about = {"bus2": "heat", "efficiency": 0.02, "efficiency2": 0.2, "p_nom": 100}
    n.add("Link", "cell", bus0="AC", bus1="H2", carrier="cell", **about)
    n.add("Load", "factory", bus="H2", p_set=2)
    n.add("Load", "homes", bus="heat", p_set=20)
    n.add("Generator", "kiln", bus="process", p_nom=100, p_min_pu=1)
    about = {"bus2": "co2", "efficiency": 0.9, "efficiency2": 0.1, "p_nom": 100}
    n.add("Link", "CC", bus0="process", bus1="stored", carrier="CC", **about)
    for name in ("stored", "co2"):
        n.add("Store", f"{name} tank", bus=name, e_nom=999)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    found = call("get_energy_flows")
    # The hydrogen is in tonnes, so the rest is no loss.
    assert not any("Losses" in pair for pair in flows(found))
    assert sum("another unit" in note for note in found["notes"]) == 1
    some = {"bus_carrier": ["process", "stored"]}
    found = call("get_energy_flows", where=some)
    assert found["label"] == "Flows"
    assert flows(found)["CC", "stored"] == 90
    assert not any("Losses" in pair for pair in flows(found))
