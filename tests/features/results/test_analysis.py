from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.results import choices, picking
from gridduet.features.results.facts import facts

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
        ("net_balance", "energy_balance", "AC"),
        ("net_balance", "energy_balance", "heat"),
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
    for metric in ("net_balance", "supply", "withdrawal"):
        whole = totals(solved("get_analysis", metric=metric, where=AC))
        found = solved("get_analysis_over_time", metric=metric, where=AC, points=100)
        for part in found["parts"]:
            energy = hours @ np.array(part["values"])
            assert energy == pytest.approx(whole.get(part["key"], 0), abs=0.1), metric


def test_curtailment_over_time_adds_up(solved: Any, session: Session) -> None:
    n = session.results
    assert n is not None
    hours = n.snapshot_weightings.generators.to_numpy()
    for where in (None, {"carrier": ["wind"]}):
        ask = {"metric": "curtailment", "where": where}
        whole = {k: v for k, v in totals(solved("get_analysis", **ask)).items() if v}
        assert whole
        found = solved("get_analysis_over_time", **ask, points=100)
        assert found["unit"] == "MW"
        assert {part["key"] for part in found["parts"]} == whole.keys()
        for part in found["parts"]:
            energy = hours @ np.array(part["values"])
            assert energy == pytest.approx(whole[part["key"]], abs=0.1)


def sides(found: Any) -> dict[tuple[str, str, str], float]:
    """The values of an energy balance by group, part and side."""
    return {
        (group["key"], part["key"], part["side"]): value
        for group in found["groups"]
        for part, value in zip(found["parts"], group["values"], strict=True)
        if value
    }


def test_a_balance_has_supply_and_withdrawal(solved: Any, session: Session) -> None:
    n = session.results
    assert n is not None
    options = {"groupby": ["bus_carrier", "carrier"], "nice_names": False}
    found = sides(
        solved(
            "get_analysis",
            metric="energy_balance",
            group_by="bus_carrier",
            split_by="carrier",
        )
    )
    # What is stored does not cancel out, and the line only passes on.
    assert ("AC", "battery", "supply") in found
    assert ("AC", "battery", "withdrawal") in found
    assert not any(part == "Line" for _, part, _ in found)
    for side, sign in {"supply": 1, "withdrawal": -1}.items():
        expected = getattr(n.statistics, side)(**options)
        expected = expected.drop("Line", errors="ignore")
        for (type_, kind, carrier), value in expected.items():
            part = "Demand" if type_ == "Load" else carrier
            assert found.get((kind, part, side), 0) == pytest.approx(
                sign * value, rel=1e-4, abs=0.1
            )
    for kind in ("AC", "heat"):
        values = [value for (group, *_), value in found.items() if group == kind]
        assert sum(values) == pytest.approx(0, abs=0.1)


def test_a_line_counts_where_it_leaves_a_group(solved: Any, session: Session) -> None:
    n = session.results
    assert n is not None
    hours = n.snapshot_weightings.generators
    flow = n.lines_t.p0["DE-FR"]
    ask = {"metric": "energy_balance", "split_by": "carrier", "where": AC}
    found = sides(solved("get_analysis", group_by="country", **ask))
    sold = hours @ flow.clip(lower=0)
    bought = hours @ flow.clip(upper=0)
    line = {key: value for key, value in found.items() if key[1] == "Line"}
    expected = {
        ("DE", "Line", "withdrawal"): -sold,
        ("FR", "Line", "supply"): sold,
        ("DE", "Line", "supply"): -bought,
        ("FR", "Line", "withdrawal"): bought,
    }
    expected = {key: value for key, value in expected.items() if abs(value) > 1}
    assert expected
    assert line == pytest.approx(expected, rel=1e-3)
    # The same if only one of its ends is selected.
    fr = [{"type": "Bus", "name": "FR"}]
    only = solved("get_analysis", metric="energy_balance", components=fr)
    line = {key[2]: value for key, value in sides_of(only, "Line").items()}
    assert line == pytest.approx(
        {side: v for (land, _, side), v in expected.items() if land == "FR"}, rel=1e-3
    )


def sides_of(found: Any, group: str) -> dict[tuple[str, str, str], float]:
    return {key: value for key, value in sides(found).items() if key[0] == group}


def test_both_sides_over_time_add_up_to_the_totals(
    solved: Any, session: Session
) -> None:
    n = session.results
    assert n is not None
    hours = n.snapshot_weightings.generators.to_numpy()
    for by in ("carrier", "country", "bus_carrier"):
        ask = {"metric": "energy_balance", "where": AC}
        whole = solved("get_analysis", group_by=by, **ask)
        expected = {(key, side): v for (key, _, side), v in sides(whole).items()}
        found = solved("get_analysis_over_time", split_by=by, points=100, **ask)
        energy = {
            (part["key"], part["side"]): hours @ np.array(part["values"])
            for part in found["parts"]
        }
        assert energy == pytest.approx(expected, rel=1e-4, abs=0.1), by
    sorted_ = solved("get_analysis_over_time", sort=True, **ask)
    assert {part["side"] for part in sorted_["parts"]} == {"supply", "withdrawal"}


def test_small_parts_of_a_balance_keep_their_side(solved: Any) -> None:
    ask = {"metric": "energy_balance", "group_by": "name", "where": AC}
    every = sides(solved("get_analysis", **ask))
    few = solved("get_analysis", limit=2, **ask)
    assert few["groups"][-1]["label"] == "Other"
    for side in ("supply", "withdrawal"):
        amounts = [
            sum(value for key, value in found.items() if key[2] == side)
            for found in (every, sides(few))
        ]
        assert amounts[0] == pytest.approx(amounts[1])


def test_a_pattern_of_the_balance_is_net(solved: Any) -> None:
    ask = {"split_by": "carrier", "part": "battery", "where": AC}
    found = solved("get_day_pattern", metric="energy_balance", **ask)
    assert found["label"] == "Net balance"
    assert found == solved("get_day_pattern", metric="net_balance", **ask)


def test_charts_of_a_balance_have_usual_groups(solved: Any) -> None:
    def usual(
        chart: str = "bars", are_composites: bool = False, **about: Any
    ) -> tuple[str, str | None]:
        # The GUI gets what the agent asks for, and has the same defaults.
        solved("show_statistics", metric="energy_balance", chart=chart, **about)
        group, split = about.get("group_by"), about.get("split_by")
        return choices.usual_groups(
            "energy_balance", chart, group, split, are_composites
        )

    assert usual() == ("bus_carrier", "carrier")
    assert usual("time") == ("carrier", None)
    assert usual("table") == ("carrier", None)
    assert usual("map") == ("bus", None)
    assert usual(are_composites=True) == ("composite", None)
    # A choice stays as it is.
    assert usual(group_by="bus_carrier") == ("bus_carrier", None)
    assert usual(split_by="carrier") == ("bus_carrier", "carrier")
    assert usual(split_by="country") == ("carrier", "country")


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


def test_large_networks_look_up_a_type_once(
    solved: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    first_port = picking.first_port

    def counting(n: pypsa.Network, type_: str) -> str:
        asked.append(type_)
        return first_port(n, type_)

    monkeypatch.setattr(picking, "first_port", counting)
    solved("get_analysis", metric="total_cost")
    assert asked
    assert len(asked) == len(set(asked))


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


@pytest.fixture
def small(call: Any, session: Session) -> Any:
    """Solves one bus with a gas plant and whatever a test adds."""

    def solve(change: Any) -> Any:
        n = pypsa.Network(snapshots=pd.date_range("2030-01-01", periods=4, freq="h"))
        n.add("Bus", ["a", "b"], carrier="AC")
        n.add("Load", "town", bus="a", p_set=[80, 90, 110, 120])
        n.add("Generator", "gas", bus="a", carrier="gas", p_nom=100, marginal_cost=50)
        n.add("Line", "a-b", bus0="a", bus1="b", x=0.1, s_nom=50)
        change(n)
        session.replace_network(n, None)
        call("optimize")
        call.wait_for_run()
        return call

    return solve


def shed(n: pypsa.Network) -> None:
    options = {"bus": "a", "carrier": "shed", "marginal_cost": 1000}
    n.add("Generator", "shed", p_nom=np.inf, **options)


def test_an_infinite_capacity_hides_nothing(small: Any) -> None:
    call = small(shed)
    assert totals(call("get_analysis", metric="capacity")) == {
        "gas": 100,
        "shed": "inf",
    }
    values = totals(call("get_analysis", metric="market_value"))
    assert values["shed"] == pytest.approx(1000)
    rows = {row["carrier"]: row for row in call("get_statistics")["carriers"]}
    assert rows["shed"]["market_value"] == pytest.approx(1000)


def test_inactive_components_curtail_nothing(small: Any) -> None:
    def change(n: pypsa.Network) -> None:
        shed(n)
        options = {"bus": "a", "carrier": "wind", "p_nom": 70}
        n.add("Generator", "wind", p_max_pu=[0.5] * 4, active=False, **options)

    assert totals(small(change)("get_analysis", metric="curtailment")) == {}


@pytest.mark.parametrize("column", ["port", "bus_carrier", "type"])
def test_columns_of_the_buses_can_have_any_name(small: Any, column: str) -> None:
    def change(n: pypsa.Network) -> None:
        shed(n)
        n.add("Bus", "c", carrier="AC")
        n.buses[column] = ["r1", "r1", "r2"]

    call = small(change)
    call("get_analysis_choices")
    assert totals(call("get_analysis", metric="supply"))["gas"] == pytest.approx(370)
    call("get_dispatch")


def test_unknown_prices_are_not_zero(small: Any) -> None:
    def change(n: pypsa.Network) -> None:
        shed(n)
        n.generators["committable"] = n.generators.index == "gas"

    call = small(change)
    assert not call("get_analysis_choices")["has_prices"]
    for metric in ("revenue", "market_value", "price"):
        assert totals(call("get_analysis", metric=metric)) == {}


def test_the_total_cost_is_that_of_pypsa(small: Any, session: Session) -> None:
    def change(n: pypsa.Network) -> None:
        shed(n)
        n.generators.loc["gas", ["fom_cost", "capital_cost"]] = [7, 3]

    found = small(change)("get_analysis", metric="total_cost")
    assert session.results is not None
    expected = session.results.statistics.system_cost().sum()
    assert found["total"] == pytest.approx(expected)


def test_a_selected_line_is_shown(small: Any) -> None:
    line = [{"type": "Line", "name": "a-b"}]
    found = small(shed)("get_analysis", metric="capacity", components=line)
    assert totals(found) == {"Line": 50}


def test_a_component_counts_where_the_filter_looks(solved: Any) -> None:
    question = {"metric": "capacity", "where": {"type": ["Line"], "country": ["FR"]}}
    found = totals(solved("get_analysis", group_by="country", **question))
    assert found == {"FR": pytest.approx(40)}
    # Without the filter it counts in one of its countries, and is only found there.
    question["where"] = {"type": ["Line"]}
    (place,) = totals(solved("get_analysis", group_by="country", **question))
    for country in ("DE", "FR"):
        groups = {"country": [country]}
        members = solved("find_result_components", groups=groups, **question)
        assert len(members) == (country == place)


def test_buses_without_a_country_are_found(solved: Any, session: Session) -> None:
    session.network.buses.loc["FR", "country"] = np.nan
    solved("optimize")
    solved.wait_for_run()
    question = {"metric": "supply", "where": AC}
    assert "" in totals(solved("get_analysis", group_by="country", **question))
    found = solved("find_result_components", groups={"country": [""]}, **question)
    assert {"type": "Generator", "name": "FR gas"} in found


@pytest.fixture
def uneven(call: Any, session: Session) -> Any:
    """Three days, in which the three weightings of a snapshot differ."""
    n = session.network
    n.set_snapshots(pd.date_range("2030-06-01", periods=72, freq="h"))
    random = np.random.default_rng(1)
    for column in n.snapshot_weightings:
        n.snapshot_weightings[column] = random.uniform(0.5, 6, 72)
    n.snapshot_weightings["objective"] *= 2
    n.loads.p_set = 500.0
    load = random.uniform(300, 900, 72)
    n.loads_t.p_set = pd.DataFrame({n.loads.index[0]: load}, index=n.snapshots)
    call("optimize")
    call.wait_for_run()
    return call


def test_means_over_time_fit_the_energy(uneven: Any, session: Session) -> None:
    n = session.results
    assert n is not None
    hours = n.snapshot_weightings.generators.sum()
    for metric in ("net_balance", "supply", "withdrawal"):
        for split in ("type", "composite"):
            whole = totals(uneven("get_analysis", metric=metric, group_by=split))
            # Fewer points than snapshots, so that each is a mean itself.
            found = uneven(
                "get_analysis_over_time", metric=metric, split_by=split, points=5
            )
            means = {part["key"]: part["mean"] * hours for part in found["parts"]}
            assert means == pytest.approx(whole, rel=1e-4, abs=1), (metric, split)
    demand = n.statistics.withdrawal(components="Load", bus_carrier="AC").sum()
    found = uneven("get_dispatch", bus_carrier="AC")
    assert found["mean_demand"] * hours == pytest.approx(demand, rel=1e-4)


def test_a_day_pattern_counts_the_hours(uneven: Any, session: Session) -> None:
    found = uneven(
        "get_day_pattern",
        metric="energy_balance",
        part="AC",
        columns=1,
        split_by="bus_carrier",
        where={"type": ["Load"]},
    )
    n = session.results
    assert n is not None
    load = -n.loads_t.p.loc[:, n.loads.bus.map(n.buses.carrier) == "AC"].sum(axis=1)
    hours = n.snapshot_weightings.generators
    noon = n.snapshots.hour == 12
    expected = np.average(load[noon], weights=hours[noon])
    assert found["values"][12][0] == pytest.approx(expected)


def test_a_day_pattern_leaves_out_unknown_prices(uneven: Any, session: Session) -> None:
    n = session.results
    assert n is not None
    n.buses_t.marginal_price[:] = 50.0
    # The price of one bus is unknown for a day.
    n.buses_t.marginal_price.iloc[:24, 0] = np.nan
    found = uneven("get_day_pattern", metric="price", split_by="bus", columns=1)
    assert found["values"][12][0] == pytest.approx(50)


def test_prices_and_market_values_are_those_of_pypsa(
    uneven: Any, session: Session
) -> None:
    n = session.results
    assert n is not None
    options = {"groupby": "name", "nice_names": False, "round": 8}
    expected = n.statistics.market_value(components="Generator", **options)
    found = totals(uneven("get_analysis", metric="market_value", group_by="name"))
    assert found == pytest.approx(expected.dropna().to_dict(), rel=1e-4, abs=1e-3)
    prices = n.statistics.prices(groupby="name", weighting="time")
    found = totals(uneven("get_analysis", metric="price", group_by="bus"))
    assert found == pytest.approx(prices.to_dict(), rel=1e-4, abs=1e-3)


def test_a_varying_cost_counts_like_money(uneven: Any, session: Session) -> None:
    n = session.network
    cost = pd.Series(np.arange(72.0), n.snapshots)
    values = {"marginal_cost": cost.tolist()}
    gas = {"type": "Generator", "name": "Munich gas", "values": values}
    uneven("update_components", components=[gas])
    expected = np.average(cost, weights=n.snapshot_weightings.objective)
    where = {"name": ["Munich gas"]}
    ask = {"metric": "marginal_cost", "where": where}
    assert uneven("get_analysis", **ask)["total"] == pytest.approx(expected)
    found = uneven("get_analysis_over_time", **ask)
    assert found["parts"][0]["mean"] == pytest.approx(expected)


def test_composites_are_those_of_pypsa(uneven: Any, session: Session) -> None:
    """What goes round inside cancels out in the sum of PyPSA."""
    n = session.results
    assert n is not None
    for metric in ("energy_balance", "revenue"):
        by_type = getattr(n.statistics, metric)(groupby="composite", nice_names=False)
        expected = by_type.groupby("composite").sum().drop("")
        found = totals(uneven("get_analysis", metric=metric, group_by="composite"))
        assert found == pytest.approx(expected.to_dict(), rel=1e-4, abs=1), metric


def test_a_chart_says_what_its_values_are_means_of(solved: Any) -> None:
    ask = {"metric": "supply", "where": AC}
    found = solved("get_analysis_over_time", **ask, points=12)
    # The snapshots are not equally long, so there is no number of hours.
    assert (found["mean_of"], found["hours_each"]) == (4, None)
    assert solved("get_analysis_over_time", **ask, points=100)["mean_of"] == 1


def test_a_demand_curve_starts_with_its_peak(solved: Any) -> None:
    found = solved("get_analysis_over_time", metric="withdrawal", where=AC, sort=True)
    whole = np.sum([part["values"] for part in found["parts"]], axis=0)
    assert abs(whole[0]) == pytest.approx(np.abs(whole).max())
    for part in found["parts"]:
        size = np.abs(part["values"])
        assert (np.diff(size) <= 1e-6).all()


def test_prices_of_different_energy_have_no_mean(solved: Any) -> None:
    mixed = solved("get_analysis", metric="price", group_by="country")
    assert mixed["totals"] == [None]
    assert (
        solved("get_analysis", metric="price", group_by="country", where=AC)["totals"][
            0
        ]
        > 0
    )


def test_of_many_prices_those_of_the_most_energy_are_shown(
    call: Any, session: Session
) -> None:
    n = pypsa.Network(snapshots=range(2))
    for i in range(12):
        n.add("Bus", f"b{i}", carrier=f"c{i}")
        n.add("Load", f"l{i}", bus=f"b{i}", p_set=100.0 - i)
        # What hardly anyone needs is the most expensive.
        n.add("Generator", f"g{i}", bus=f"b{i}", p_nom=1000.0, marginal_cost=1.0 + i)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    found = call("get_analysis_over_time", metric="price", split_by="bus_carrier")
    shown = [part["key"] for part in found["parts"]]
    assert shown == [f"c{i}" for i in range(len(shown))]
    assert found["left_out"] == 12 - len(shown) > 0


def test_alternating_and_direct_current_have_a_common_mean(small: Any) -> None:
    def add_direct(n: pypsa.Network) -> None:
        n.add("Carrier", ["AC", "DC"], nice_name=["Alternating", "Direct"])
        n.add("Bus", "c", carrier="DC")
        n.add("Link", "converter", bus0="a", bus1="c", p_nom=50)
        n.add("Load", "port", bus="c", p_set=10)
        shed(n)

    found = small(add_direct)("get_analysis", metric="price", group_by="bus")
    assert found["energy_carriers"] == ["Alternating", "Direct"]
    assert found["total"] > 0


def test_buses_without_coordinates_do_not_move_their_region(
    solved: Any, session: Session
) -> None:
    n = session.network
    n.c.buses.static.loc[["DE heat", "FR heat"], ["x", "y"]] = 0.0
    n.add("Bus", "atmosphere", carrier="co2", country="EU")
    n.add("Generator", "air", bus="atmosphere", carrier="gas", p_nom=1)
    solved("optimize")
    solved.wait_for_run()
    # A region of which no bus has a place stays at zero, which the map leaves out.
    found = solved("get_analysis", metric="capacity", group_by="country")
    places = {group["key"]: group["place"] for group in found["groups"]}
    assert places == {"DE": [10, 50], "FR": [2, 50], "EU": [0, 0]}
