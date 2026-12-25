from typing import Any

import pypsa
import pytest

from pypsa_gui.core.session import Session


@pytest.fixture
def solved() -> pypsa.Network:
    """One component of each shape, with results that are easy to check."""
    n = pypsa.Network(snapshots=range(2))
    n.add("Bus", ["a", "b", "c"])
    n.add("Generator", "gas", bus="a", p_nom=100, marginal_cost=10)
    n.add("Load", "town", bus="b", p_set=[40, 80])
    n.add("Load", "heat", bus="c", p_set=[10, 20])
    n.add("Link", "chp", bus0="a", bus1="b", bus2="c", p_nom=100, efficiency2=0.25)
    n.add("StorageUnit", "battery", bus="b", p_nom=10, max_hours=2)
    n.optimize(solver_name="highs")
    assert n.is_solved
    n.model.solver_model = None
    return n


def test_each_type_gets_a_table_that_fits(
    call: Any, session: Session, solved: pypsa.Network
) -> None:
    session.replace_network(solved, None)
    tables = {table["type"]: table for table in call("get_results")["tables"]}
    assert list(tables) == ["Bus", "Link", "Generator", "StorageUnit"]
    keys = {t: [c["key"] for c in table["columns"]] for t, table in tables.items()}
    assert keys == {
        "Bus": ["mean_price"],
        "Link": ["max_loading", "capacity"],
        "Generator": ["bus", "energy", "capacity"],
        "StorageUnit": ["bus", "max_energy", "capacity"],
    }
    assert tables["Link"]["columns"][1]["unit"] == "MW"
    assert tables["Link"]["rows"][0]["max_loading"] == pytest.approx(0.8)
    assert tables["Generator"]["rows"][0]["energy"] == pytest.approx(120)
    for table in tables.values():
        for row in table["rows"]:
            assert set(row) == {"name", *keys[table["type"]]}
    assert all(len(t["rows"]) == 1 for t in call("get_results", limit=1)["tables"])


def test_types_without_results_over_time_say_so(
    call: Any, session: Session, solved: pypsa.Network
) -> None:
    solved.add("Carrier", "gas-carrier")
    session.replace_network(solved, None)
    assert call("get_results", type="Carrier", name="gas-carrier")["series"] == {}
    battery = call("get_results", type="StorageUnit", name="battery")["series"]
    assert set(battery) == {"p", "state_of_charge"}
    chp = call("get_results", type="Link", name="chp")["series"]
    assert set(chp) == {"p0", "p1", "p2"}
    assert chp["p2"]["values"] == pytest.approx([-10, -20])


def test_zeros_that_pypsa_does_not_write_are_still_results(
    call: Any, session: Session
) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.add("Bus", ["a", "b"])
    n.add("Generator", "gas", bus="a", p_nom=100, marginal_cost=10)
    n.add("Load", "town", bus="a", p_set=40)
    n.add("Link", "idle", bus0="a", bus1="b", p_nom=100)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    tables = {table["type"]: table for table in call("get_results")["tables"]}
    assert tables["Link"]["rows"][0]["max_loading"] == 0
    series = call("get_results", type="Link", name="idle")["series"]
    assert series["p0"]["values"] == [0, 0]


def test_the_loading_of_a_process_ignores_its_rates(
    call: Any, session: Session
) -> None:
    n = pypsa.Network(snapshots=range(2))
    n.add("Bus", ["a", "b"])
    n.add("Generator", "gas", bus="a", p_nom=1000, marginal_cost=10)
    n.add("Load", "town", bus="b", p_set=90)
    n.add("Process", "plant", bus0="a", bus1="b", rate0=-2, rate1=1, p_nom=100)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    tables = {table["type"]: table for table in call("get_results")["tables"]}
    assert tables["Process"]["rows"][0]["max_loading"] == pytest.approx(0.9)


def test_links_of_older_files_are_in_use(
    call: Any, session: Session, solved: pypsa.Network
) -> None:
    """PyPSA wrote only `p0` for links before it had `p`."""
    expected = solved.statistics.capacity_factor()["Link"].item()
    assert expected > 0
    links = solved.c["Link"].dynamic
    links["p"] = links["p"].iloc[:, :0]
    session.replace_network(solved, None)
    found = call("get_analysis", metric="capacity_factor", group_by="type")
    used = {group["key"]: group["total"] for group in found["groups"]}
    assert used["Link"] == pytest.approx(100 * expected)
