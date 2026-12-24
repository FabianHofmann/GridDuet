from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session
from pypsa_gui.features.results.facts import facts

AC = {"bus_carrier": ["AC"]}


@pytest.fixture
def solved(call: Any, session: Session) -> Any:
    """Two countries with power, heat and hydrogen, over two days."""
    n = pypsa.Network(snapshots=pd.date_range("2030-01-01", periods=48, freq="h"))
    n.snapshot_weightings.loc[:] = np.linspace(1, 3, 48)[:, None]
    n.add("Carrier", ["wind", "gas"], nice_name=["Wind power", "Gas"])
    for country, x in {"DE": 10, "FR": 2}.items():
        n.add("Bus", country, carrier="AC", x=x, y=50, country=country)
        n.add("Bus", f"{country} heat", carrier="heat", x=x, y=50, country=country)
        n.add("Load", f"{country} town", bus=country, p_set=50.0)
        n.add("Load", f"{country} homes", bus=f"{country} heat", p_set=30.0)
        n.add(
            "Link",
            f"{country} pump",
            bus0=country,
            bus1=f"{country} heat",
            carrier="heat pump",
            efficiency=3.0,
            p_nom_extendable=True,
            capital_cost=10.0,
        )
    wind = np.abs(np.sin(np.arange(48) / 5))
    n.add(
        "Generator",
        "DE wind",
        bus="DE",
        carrier="wind",
        p_max_pu=wind,
        p_nom=200.0,
        marginal_cost=1.0,
    )
    for bus, cost in {"DE": 60.0, "FR": 50.0}.items():
        n.add(
            "Generator",
            f"{bus} gas",
            bus=bus,
            carrier="gas",
            p_nom=90.0,
            capital_cost=5.0,
            marginal_cost=cost,
        )
    n.add("Line", "DE-FR", bus0="DE", bus1="FR", x=0.1, s_nom=40.0, carrier="AC")
    n.add(
        "Store", "FR battery", bus="FR", carrier="battery", e_nom=100.0, e_cyclic=True
    )
    n.add(
        "StorageUnit",
        "DE hydro",
        bus="DE",
        carrier="hydro",
        p_nom=10.0,
        max_hours=6.0,
        cyclic_state_of_charge=True,
    )
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    assert session.run is not None and session.run.status == "solved"
    return call


def totals(found: Any) -> dict[str, float]:
    return {group["key"]: group["total"] for group in found["groups"]}


def by_carrier(values: pd.Series) -> dict[str, float]:
    """A result of PyPSA with the names that the analysis uses."""
    found: dict[str, float] = {}
    for (type_, carrier), value in values.items():
        name = "Demand" if type_ == "Load" else "Line" if type_ == "Line" else carrier
        if abs(value) > 1e-3:
            found[str(name)] = value
    return found


@pytest.mark.parametrize(
    ("metric", "method", "kind"),
    [
        ("energy_balance", "energy_balance", "AC"),
        ("energy_balance", "energy_balance", "heat"),
        ("capacity", "optimal_capacity", "heat"),
        ("capital_cost", "capex", None),
        ("operating_cost", "opex", None),
        ("revenue", "revenue", None),
        ("revenue", "revenue", "heat"),
    ],
)
def test_the_numbers_are_those_of_pypsa(
    solved: Any, session: Session, metric: str, method: str, kind: str | None
) -> None:
    where = {"bus_carrier": [kind]} if kind else None
    found = totals(solved("get_analysis", metric=metric, where=where))
    n = session.results
    assert n is not None
    expected = getattr(n.statistics, method)(
        bus_carrier=kind, groupby="carrier", nice_names=False
    )
    expected = by_carrier(expected)
    if metric == "capacity":
        assert expected.keys() == {"heat pump"}
    assert found == pytest.approx(expected, rel=1e-4, abs=1e-2)


def test_shortcuts_agree_with_pypsa(solved: Any, session: Session) -> None:
    n = session.results
    assert n is not None
    known = facts(n)
    options = {"groupby": "name", "nice_names": False, "round": 0}
    for name, values in {
        "withdrawal": known.withdrawal,
        "curtailment": known.curtailment,
        "opex": known.operating_cost,
    }.items():
        expected = getattr(n.statistics, name)(**options)
        found = values.dropna().groupby(level=[0, 1]).sum()
        shared = expected.reindex(found.index).fillna(0)
        assert found.to_numpy() == pytest.approx(shared.to_numpy(), abs=1e-4), name
    ratio = known.operation / known.capacity
    factor = n.statistics.capacity_factor(**options)
    pump = ("Link", "DE pump")
    assert ratio[(*pump, "0")] == pytest.approx(factor[pump])


def test_series_add_up_to_the_totals(solved: Any, session: Session) -> None:
    n = session.results
    assert n is not None
    hours = n.snapshot_weightings.generators.to_numpy()
    for metric in ("energy_balance", "supply", "withdrawal"):
        whole = totals(solved("get_analysis", metric=metric, where=AC))
        found = solved("get_analysis_over_time", metric=metric, where=AC, points=100)
        for part in found["parts"]:
            energy = hours @ np.array(part["values"])
            assert energy == pytest.approx(whole.get(part["key"], 0), abs=0.1), metric


def test_groups_can_be_split_and_filtered(solved: Any) -> None:
    found = solved(
        "get_analysis",
        metric="supply",
        group_by="country",
        split_by="carrier",
        where={**AC, "carrier": ["wind", "gas"]},
    )
    assert {group["key"] for group in found["groups"]} == {"DE", "FR"}
    assert {part["label"] for part in found["parts"]} == {"Wind power", "Gas"}
    for group in found["groups"]:
        assert sum(group["values"]) == pytest.approx(group["total"])
        assert group["place"] == [10 if group["key"] == "DE" else 2, 50]
    only = solved("get_analysis", metric="supply", where={**AC, "country": ["FR"]})
    assert "wind" not in totals(only)


def test_small_groups_are_summed_up(solved: Any) -> None:
    every = solved("get_analysis", metric="total_cost", group_by="name")
    few = solved("get_analysis", metric="total_cost", group_by="name", limit=2)
    assert len(few["groups"]) == 2
    assert few["groups"][-1]["label"] == "Other"
    assert few["left_out"] == len(every["groups"]) - 1
    assert sum(totals(few).values()) == pytest.approx(sum(totals(every).values()))


def test_ratios_are_not_sums_of_ratios(solved: Any, session: Session) -> None:
    n = session.results
    assert n is not None
    found = totals(solved("get_analysis", metric="capacity_factor", group_by="type"))
    gens = n.generators_t.p.mul(n.snapshot_weightings.generators, axis=0).sum().sum()
    hours = n.snapshot_weightings.generators.sum()
    expected = 100 * gens / hours / n.generators.p_nom_opt.sum()
    assert found["Generator"] == pytest.approx(expected, rel=1e-3)
    price = solved("get_analysis", metric="price", group_by="bus_carrier")
    assert not price["is_sum"]
    assert totals(price).keys() == {"AC", "heat"}


def test_only_the_selection_counts(solved: Any) -> None:
    wind = [{"type": "Generator", "name": "DE wind"}]
    found = solved("get_analysis", metric="supply", components=wind)
    assert totals(found).keys() == {"wind"}
    # A bus stands for everything at it, with what comes over its lines.
    bus = [{"type": "Bus", "name": "FR"}]
    found = totals(solved("get_analysis", metric="energy_balance", components=bus))
    assert {"gas", "Demand", "Line"} <= found.keys()
    assert "wind" not in found
    assert sum(found.values()) == pytest.approx(0, abs=0.1)


def test_a_cost_counts_once_at_any_of_its_buses(solved: Any) -> None:
    everything = totals(solved("get_analysis", metric="capital_cost"))["heat pump"]
    for kind in ("AC", "heat"):
        where = {"bus_carrier": [kind]}
        found = totals(solved("get_analysis", metric="capital_cost", where=where))
        assert found["heat pump"] == pytest.approx(everything)


def test_a_duration_curve_falls(solved: Any) -> None:
    found = solved(
        "get_analysis_over_time", metric="price", split_by="bus", sort=True, points=20
    )
    assert found["shares"][0] == 0 and found["shares"][-1] == 1
    for part in found["parts"]:
        assert part["values"] == sorted(part["values"], reverse=True)


def test_the_day_pattern_has_hours_and_days(solved: Any, session: Session) -> None:
    n = session.results
    assert n is not None
    found = solved("get_day_pattern", metric="supply", where=AC, part="wind")
    assert len(found["hours"]) == 24
    assert found["days"] == ["2030-01-01", "2030-01-02"]
    wind = n.generators_t.p["DE wind"].to_numpy()
    values = np.array(found["values"])
    assert values.T.ravel() == pytest.approx(wind, abs=1e-6)


def test_the_components_behind_a_group_are_found(solved: Any) -> None:
    where = {"carrier": ["gas"], "country": ["DE"]}
    found = solved("find_result_components", metric="supply", where=where)
    assert found == [{"type": "Generator", "name": "DE gas"}]


def test_choices_know_the_columns_of_the_buses(solved: Any) -> None:
    found = solved("get_analysis_choices")
    groupings = {grouping["key"]: grouping for grouping in found["groupings"]}
    assert [v["key"] for v in groupings["country"]["values"]] == ["DE", "FR"]
    assert groupings["country"]["is_place"] and not groupings["carrier"]["is_place"]
    assert found["main_bus_carrier"] == "AC"
    assert found["has_prices"]


def test_wrong_questions_get_a_clear_answer(solved: Any) -> None:
    with pytest.raises(ActionError, match="Cannot group by 'colour'"):
        solved("get_analysis", metric="supply", group_by="colour")
    with pytest.raises(ActionError, match="no values over time"):
        solved("get_analysis_over_time", metric="capital_cost")


def test_a_new_run_brings_new_numbers(solved: Any, session: Session) -> None:
    before = totals(solved("get_analysis", metric="operating_cost"))["gas"]
    session.network.generators.loc[["DE gas", "FR gas"], "marginal_cost"] *= 2
    solved("optimize")
    solved.wait_for_run()
    after = totals(solved("get_analysis", metric="operating_cost"))["gas"]
    assert after == pytest.approx(2 * before, rel=0.05)


def test_a_network_without_lines_or_loads(call: Any, session: Session) -> None:
    n = pypsa.Network()
    n.add("Bus", "a")
    n.add("Generator", "gas", bus="a", p_nom=1, marginal_cost=1)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    for metric in call("get_analysis_choices")["metrics"]:
        call("get_analysis", metric=metric["key"])
        call("get_analysis", metric=metric["key"], group_by="bus", split_by="carrier")
        if metric["over_time"]:
            call("get_analysis_over_time", metric=metric["key"])
            call("get_analysis_over_time", metric=metric["key"], sort=True)
    call("get_statistics")
    call("get_dispatch")
