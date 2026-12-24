from typing import Any

import numpy as np
import pypsa
import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session


@pytest.fixture
def results(call: Any) -> Any:
    """The example network after a run."""
    call("optimize")
    call.wait_for_run()
    return call


def test_the_carriers_explain_the_cost_and_the_demand(
    results: Any, session: Session
) -> None:
    found = results("get_statistics")
    rows = {(row["type"], row["label"]): row for row in found["carriers"]}
    assert found["total_cost"] == pytest.approx(found["objective"], rel=1e-4)

    generated = sum(r["supplied"] for (t, _), r in rows.items() if t == "Generator")
    battery = rows["Store", "battery"]
    demand = rows["Load", "Demand"]["withdrawn"]
    lost = battery["withdrawn"] - battery["supplied"]
    assert generated == pytest.approx(demand + lost, rel=1e-4)

    assert battery["capacity_unit"] == "MWh"
    # Only wind and sun change over time, so only they can be curtailed.
    curtailed = {label for (_, label), r in rows.items() if r["curtailed"] is not None}
    assert curtailed == {"wind", "solar"}
    assert len({row["color"] for row in rows.values()}) >= 5


def test_the_dispatch_is_balanced(results: Any) -> None:
    found = results("get_dispatch")
    assert len(found["snapshots"]) == len(found["price"]) == 24
    supply = np.sum([area["values"] for area in found["supply"]], axis=0)
    assert supply == pytest.approx(np.array(found["demand"]), rel=1e-3)


def test_a_bus_imports_what_it_does_not_produce(results: Any) -> None:
    found = results("get_dispatch", bus="Hannover")
    # Hannover has only a load, so everything comes from its neighbours.
    assert [area["label"] for area in found["supply"]] == ["Net import"]
    assert found["supply"][0]["values"] == pytest.approx(found["demand"])


def test_many_snapshots_are_averaged(results: Any) -> None:
    everything = results("get_dispatch")
    found = results("get_dispatch", start=4, count=10, points=4)
    assert found["positions"] == [4, 7, 10, 13]
    assert found["snapshots"] == [everything["snapshots"][i] for i in (4, 7, 10, 13)]
    demand = everything["demand"]
    assert found["demand"][0] == pytest.approx(np.mean(demand[4:7]))
    assert found["demand"][-1] == pytest.approx(demand[13])


def test_a_snapshot_has_flows_and_prices(results: Any, session: Session) -> None:
    found = results("get_snapshot", index=14)
    n = session.results
    assert n is not None
    assert {branch["name"] for branch in found["branches"]} == set(n.lines.index)
    loading = [branch["loading"] for branch in found["branches"]]
    assert loading == sorted(loading, reverse=True)
    flow = next(b for b in found["branches"] if b["name"] == "Berlin-Munich")
    assert flow["power"] == pytest.approx(n.lines_t.p0["Berlin-Munich"].iloc[14])
    assert len(results("get_snapshot", index=14, limit=2)["buses"]) == 2


def test_energy_carriers_are_kept_apart(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=range(3))
    n.add("Bus", "power", carrier="AC")
    n.add("Bus", "warmth", carrier="heat")
    n.add("Generator", "gas", bus="power", carrier="gas", p_nom=100, marginal_cost=10)
    n.add("Load", "town", bus="power", p_set=40)
    n.add("Load", "homes", bus="warmth", p_set=30)
    n.add(
        "Link",
        "pump",
        bus0="power",
        bus1="warmth",
        carrier="heat pump",
        efficiency=3,
        p_nom=50,
    )
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()

    # The highest demand comes first.
    power = call("get_dispatch")
    assert power["bus_carrier"] == "AC"
    pump = {area["label"]: area["values"][0] for area in power["supply"]}
    assert pump == pytest.approx({"gas": 50, "heat pump": -10})
    heat = call("get_dispatch", bus_carrier="heat")
    assert heat["price"] == pytest.approx([10 / 3] * 3)
    assert heat["supply"][0]["values"] == pytest.approx([30] * 3)


@pytest.mark.parametrize(
    ("action", "arguments", "message"),
    [
        ("get_dispatch", {"bus": "Paris"}, "Paris"),
        ("get_dispatch", {"bus_carrier": "heat"}, "heat"),
        ("get_dispatch", {"start": 24}, "24 snapshots"),
        ("get_snapshot", {"index": 24}, "24 snapshots"),
        ("get_statistics", {"step": "other"}, "other"),
    ],
)
def test_wrong_questions_get_an_answer(
    results: Any, action: str, arguments: dict[str, Any], message: str
) -> None:
    with pytest.raises(ActionError, match=message):
        results(action, **arguments)
