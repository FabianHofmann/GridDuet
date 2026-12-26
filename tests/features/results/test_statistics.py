from typing import Any

import numpy as np
import pypsa
import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session


@pytest.fixture
def results(call: Any) -> Any:
    """The example network after a run."""
    solve(call)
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
    stored = [r for (t, _), r in rows.items() if t in {"Store", "Link"}]
    lost = sum(r["withdrawn"] - r["supplied"] for r in stored)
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
    found = results("get_dispatch", components=[{"type": "Bus", "name": "Hannover"}])
    # Hannover has only a load, so everything comes from its neighbours.
    assert [area["label"] for area in found["supply"]] == ["Net import"]
    assert found["supply"][0]["values"] == pytest.approx(found["demand"])


def test_the_overview_counts_only_the_selection(results: Any, session: Session) -> None:
    wind = [{"type": "Generator", "name": "Hamburg wind"}]
    power = results("get_dispatch", components=wind)
    assert [area["label"] for area in power["supply"]] == ["wind"]
    assert set(power["demand"]) == {0}
    # Its price is that of its bus.
    n = session.results
    assert n is not None
    price = n.buses_t.marginal_price["Hamburg"]
    assert power["price"] == pytest.approx(price.to_list())
    found = results("get_statistics", components=wind)
    everything = results("get_statistics")
    assert found["carriers"] == [
        row for row in everything["carriers"] if row["carrier"] == "wind"
    ]
    assert found["total_cost"] == pytest.approx(found["carriers"][0]["operating_cost"])

    # A bus stands for everything at it, also if that is selected as well.
    munich = {"type": "Bus", "name": "Munich"}
    results("select", groups=[{"group": "bus", "label": "Munich"}])
    assert len(session.selection) > 2
    for action in ("get_dispatch", "get_statistics"):
        alone = results(action, components=[munich])
        assert results(action, components=session.selection) == alone

    # A carrier stands for all that has it.
    carrier = [{"type": "Carrier", "name": "wind"}]
    for action in ("get_dispatch", "get_statistics"):
        assert results(action, components=carrier) == results(action, components=wind)

    # Lines pass on what others supply.
    line = [{"type": "Line", "name": "Berlin-Munich"}]
    assert results("get_dispatch", components=line)["bus_carriers"] == []
    rows = results("get_statistics", components=line)["carriers"]
    assert [row["type"] for row in rows] == ["Line"]


def test_what_is_newer_than_the_results_is_missing(results: Any) -> None:
    new = {"type": "Bus", "name": "Bremen"}
    results("create_components", components=[new | {"values": {}}])
    for action in ("get_dispatch", "get_statistics"):
        found = results(action, components=[new])
        assert found["missing"] == [new]
        assert results(action)["missing"] == []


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
    assert {branch["name"] for branch in found["branches"]} == {
        *n.lines.index,
        *n.links.index,
    }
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
    solve(call)

    # The highest demand comes first.
    power = call("get_dispatch")
    assert power["bus_carrier"] == "AC"
    pump = {area["label"]: area["values"][0] for area in power["supply"]}
    assert pump == pytest.approx({"gas": 50, "heat pump": -10})
    heat = call("get_dispatch", bus_carrier="heat")
    assert heat["price"] == pytest.approx([10 / 3] * 3)
    assert heat["supply"][0]["values"] == pytest.approx([30] * 3)

    # What is at a bus of one kind only shows this kind.
    homes = [{"type": "Load", "name": "homes"}]
    found = call("get_dispatch", components=homes, bus_carrier="AC")
    assert (found["bus_carrier"], found["bus_carriers"]) == ("heat", ["heat"])
    # Of a link that is selected with one of its buses, only that end counts.
    pump_ = [{"type": "Link", "name": "pump"}, {"type": "Bus", "name": "warmth"}]
    found = call("get_dispatch", components=pump_)
    assert found["bus_carriers"] == ["heat"]
    assert call("get_dispatch", components=pump_[:1])["bus_carriers"] == ["AC", "heat"]


def one_bus(session: Session, hours: tuple[float, ...] = (1, 1)) -> pypsa.Network:
    n = pypsa.Network(snapshots=range(len(hours)))
    n.snapshot_weightings.loc[:] = np.array(hours)[:, None]
    n.add("Bus", "a")
    n.add("Generator", "gas", bus="a", carrier="gas", p_nom=100, marginal_cost=10)
    session.replace_network(n, None)
    return session.network


def solve(call: Any) -> None:
    call("optimize")
    call.wait_for_run()
    assert call.session.run.status == "solved", call.session.run.message


def test_a_run_with_unit_commitment_has_no_prices(call: Any, session: Session) -> None:
    n = one_bus(session)
    n.add("Load", "town", bus="a", p_set=40)
    n.generators.committable = True
    solve(call)
    found = call("get_statistics")
    assert [price["price"] for price in found["prices"]] == [None]
    assert found["carriers"][0]["market_value"] is None
    dispatch = call("get_dispatch")
    assert dispatch["price"] == [None, None]
    assert dispatch["mean_price"] is None
    assert call("get_dispatch", points=1)["price"] == [None]
    assert call("get_snapshot", index=0)["buses"][0]["price"] is None
    assert call("get_results", type="Bus", name="a")["series"] == {}


def test_free_energy_has_a_price_of_zero(call: Any, session: Session) -> None:
    n = one_bus(session)
    n.add("Load", "town", bus="a", p_set=40)
    n.generators.marginal_cost = 0.0
    n.add("Generator", "oil", bus="a", carrier="oil", p_nom=100, marginal_cost=100)
    solve(call)
    assert [price["price"] for price in call("get_statistics")["prices"]] == [0]
    assert call("get_dispatch")["price"] == [0, 0]


def test_means_respect_how_long_a_snapshot_lasts(call: Any, session: Session) -> None:
    n = one_bus(session, hours=(8000, 760))
    n.add("Generator", "oil", bus="a", carrier="oil", p_nom=100, marginal_cost=100)
    n.add("Load", "town", bus="a", p_set=[10, 190])
    solve(call)
    found = call("get_dispatch")
    assert found["mean_demand"] == pytest.approx((10 * 8000 + 190 * 760) / 8760)
    price = (10 * 8000 + 100 * 760) / 8760
    assert found["mean_price"] == pytest.approx(price)
    # The same price everywhere, so that the panels agree.
    assert call("get_statistics")["prices"][0]["price"] == pytest.approx(price)
    buses = call("get_results")["tables"][0]["rows"]
    assert buses[0]["mean_price"] == pytest.approx(price)


def test_a_process_in_reverse_has_a_negative_flow(call: Any, session: Session) -> None:
    n = one_bus(session)
    n.add("Bus", "consumer")
    n.add("Load", "town", bus="consumer", p_set=40)
    n.add("Process", "pump", bus0="consumer", bus1="a", rate0=1, rate1=-0.5, p_nom=100)
    solve(call)
    flow = call("get_snapshot", index=0)["branches"][0]
    assert flow["power"] == pytest.approx(-40)
    assert flow["loading"] == pytest.approx(0.4)


def test_an_idle_type_supplies_zero(call: Any, session: Session) -> None:
    n = one_bus(session)
    n.add("Load", "town", bus="a", p_set=40)
    n.add("Bus", "b")
    n.add("Link", "idle", bus0="a", bus1="b", carrier="DC", p_nom=10)
    n.links_t.p_max_pu["idle"] = [0.5, 1.0]
    solve(call)
    rows = {row["type"]: row for row in call("get_statistics")["carriers"]}
    assert rows["Link"]["supplied"] == 0
    assert rows["Link"]["curtailed"] == pytest.approx(15)


def test_only_a_new_run_changes_the_identity_of_the_results(
    results: Any, session: Session
) -> None:
    before = session.summary(0)["results"]
    assert before
    change = {"type": "Load", "name": "Munich load", "values": {"p_set": 1}}
    results("update_components", components=[change])
    assert session.summary(0)["results"] == before | {"outdated": True}
    results("undo")
    assert session.summary(0)["results"] == before
    solve(results)
    after = session.summary(0)["results"]
    assert after and after["id"] == before["id"] + 1


@pytest.mark.parametrize(
    ("action", "arguments", "message"),
    [
        (
            "get_dispatch",
            {"components": [{"type": "Bus", "name": "Paris"}]},
            "Paris",
        ),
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
