"""The chart over the years, of investment periods and of a network for each year."""

from typing import Any

import pandas as pd
import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.core.pathways import split
from gridduet.core.session import Session


def network(demand: float, name: str) -> pypsa.Network:
    n = pypsa.Network(snapshots=pd.date_range("2013-01-01", periods=2, freq="h"))
    n.name = name
    n.add("Carrier", ["wind", "gas"])
    n.add("Bus", "A", carrier="AC")
    n.add("Load", "town", bus="A", p_set=demand)
    n.add("Generator", "wind", bus="A", carrier="wind", p_nom=5, marginal_cost=1)
    n.add("Generator", "gas", bus="A", carrier="gas", p_nom=90, marginal_cost=50)
    n.optimize(log_to_console=False)
    return n


DEMAND = {"early_2030": 10, "early_2040": 20, "late_2030": 30, "late_2040": 50}


@pytest.fixture
def four(call: Any, session: Session) -> Any:
    """Two pathways with a network for each of two years."""
    for name, demand in DEMAND.items():
        session.add_network(network(demand, name), None)
    names = {each["name"]: each["id"] for each in call("get_state")["networks"]}
    assert set(names) == set(DEMAND)
    return call, names


def pathways(found: Any, **only: str) -> dict[str, dict[int, float]]:
    """The values of each group over the years."""
    places = {one["case"]: one for one in found["years"]}
    lines: dict[str, dict[int, float]] = {}
    for group in found["groups"]:
        place = places[group["case"]]
        if only.get("pathway", place["pathway"]) == place["pathway"]:
            lines.setdefault(group["key"], {})[place["year"]] = group["total"]
    return lines


def test_a_name_tells_the_year() -> None:
    assert split("early_2030") == (2030, "early")
    assert split("2040 late") == (2040, "late")
    assert split("weather2013_s_50_2045") == (2045, "weather2013_s_50")
    assert split("base (2030)") == (2030, "base")
    assert split("base_2030 (2)") == (2030, "base 2")
    assert split("Example 12030") == (None, "Example 12030")


def test_one_line_for_each_pathway(four: Any) -> None:
    call, names = four
    demand = {"metric": "supply", "over_years": True}
    found = call("get_analysis", **demand, group_by="pathway")
    # Two snapshots each, and all networks although only one is shown.
    early, late = {2030: 20, 2040: 40}, {2030: 60, 2040: 100}
    assert pathways(found) == {"early": early, "late": late}
    assert {one["network"] for one in found["years"]} == set(names.values())
    # Each technology, in one pathway after the other.
    found = call("get_analysis", **demand, group_by="carrier")
    assert pathways(found, pathway="early") == {
        "gas": {2030: 10, 2040: 30},
        "wind": {2030: 10, 2040: 10},
    }
    chosen = {"networks": [names["early_2030"], names["early_2040"]]}
    found = call("get_analysis", **demand, group_by="pathway", cases=chosen)
    assert pathways(found) == {"early": early}
    with pytest.raises(ActionError, match="cannot be network"):
        call("get_analysis", **demand, group_by="network")


def test_the_year_can_be_set(four: Any, session: Session) -> None:
    call, names = four
    question = {"metric": "supply", "over_years": True, "group_by": "pathway"}
    late = names["late_2040"]
    new = {"network": late, "year": 2050, "pathway": "early"}
    told = call("set_pathways", networks=[new])
    assert [(n["year"], n["pathway"]) for n in told if n["id"] == late] == [
        (2050, "early")
    ]
    found = pathways(call("get_analysis", **question))
    assert found == {"early": {2030: 20, 2040: 40, 2050: 100}, "late": {2030: 60}}
    # What is not given stays, and two in one year need a line each.
    call("set_pathways", networks=[{"network": late, "year": 2040}])
    found = pathways(call("get_analysis", **question))
    assert found["early"] == {2030: 20, 2040: 40}
    assert found["late_2040"] == {2040: 100}
    # Without a year it has no place.
    call("set_pathways", networks=[{"network": late, "year": None}])
    found = call("get_analysis", **question, cases={"networks": list(names.values())})
    assert "late_2040" not in pathways(found)
    assert any("'late_2040' has no year" in note for note in found["notes"])
    with pytest.raises(ActionError, match="no open network"):
        call("set_pathways", networks=[{"network": 999, "year": 2040}])


def test_the_chart_needs_years(call: Any, session: Session) -> None:
    session.replace_network(network(10, "alone_2030"), None)
    with pytest.raises(ActionError, match="set_pathways"):
        call("show_statistics", metric="supply", chart="years")


def test_periods_are_years(call: Any, session: Session) -> None:
    n = network(10, "plan")
    n.set_investment_periods([2030, 2040, 2050])
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    call("show_statistics", metric="supply", chart="years")
    question = {"metric": "supply", "over_years": True}
    found = call("get_analysis", **question, group_by="pathway")
    assert pathways(found) == {"plan": {2030: 20, 2040: 20, 2050: 20}}
    assert all(one["is_period"] for one in found["years"])
    some = call("get_analysis", **question, cases={"periods": [2030, 2050]})
    assert pathways(some)["gas"] == {2030: 10, 2050: 10}
    # It follows each run, because all is in this network.
    block = {"kind": "chart", "metric": "supply", "chart": "years"}
    report = call("edit_report", add=[block])
    assert report["blocks"][-1]["kept_chart"] is None
    with pytest.raises(ActionError, match="no `difference`"):
        cases = {"periods": [2030, 2050], "difference": "period"}
        call("edit_report", add=[block | {"cases": cases}])


def test_a_report_keeps_the_years_of_other_networks(four: Any) -> None:
    call, _ = four
    block = {"kind": "chart", "metric": "supply", "chart": "years", "id": "way"}
    report = call("edit_report", add=[block])
    kept = report["blocks"][-1]["kept_chart"]
    assert set(kept["networks"]) == set(DEMAND)
    answer = call("get_report", numbers_of="way")["numbers"]
    assert answer["group_by"] == "pathway"
    assert pathways(answer["analysis"])["late"] == {2030: 60, 2040: 100}
