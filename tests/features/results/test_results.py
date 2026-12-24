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
