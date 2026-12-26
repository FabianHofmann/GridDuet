"""A composite is one element: its results are what it exchanges with the network."""

from typing import Any

import pytest

from gridduet.core import groups
from gridduet.core.refs import Shown
from gridduet.core.session import Session
from gridduet.features.results.actions import as_shown
from gridduet.features.results.analysis import default_group
from gridduet.features.results.facts import facts

HEAT_PLANT = """
name: heat_plant
description: a heat pump and a hot water tank between power and heat
parameters: {power: null, heat: null}
components:
  Bus:
    water: {carrier: heat}
  Link:
    pump: {bus0: $power, bus1: "@water", carrier: heat pump, efficiency: 3,
           p_nom_extendable: true, capital_cost: 10}
    outlet: {bus0: "@water", bus1: $heat, carrier: heat outlet, p_nom_extendable: true}
  Store:
    tank: {bus: "@water", carrier: hot water, e_nom: 500, e_cyclic: true}
"""
PLANT = [{"type": "Composite", "name": "Plant"}]


@pytest.fixture
def results(call: Any, session: Session) -> Any:
    n = session.network
    n.add("Bus", "Berlin heat", carrier="heat")
    n.add("Load", "Heating", bus="Berlin heat", p_set=100)
    call("define_composite", definition=HEAT_PLANT)
    values = {"power": "Berlin", "heat": "Berlin heat"}
    call("edit_composite", type="heat_plant", name="Plant", values=values)
    call("optimize")
    call.wait_for_run()
    return call


def balance(found: Any) -> dict[str, float]:
    return {g["key"]: pytest.approx(g["total"], abs=0.1) for g in found["groups"]}


def test_only_what_crosses_the_outside_counts(results: Any) -> None:
    found = results("get_statistics", components=PLANT)
    rows = {row["carrier"]: row for row in found["carriers"]}
    assert rows["heat pump"]["withdrawn"] == pytest.approx(800)
    assert rows["heat outlet"]["supplied"] == pytest.approx(2400)
    assert not rows["heat pump"]["supplied"] and not rows["heat outlet"]["withdrawn"]
    # What each part has only once is still there.
    assert rows["hot water"]["capacity"] == 500
    assert {p["bus_carrier"] for p in found["prices"]} == {"AC", "heat"}
    assert found["total_cost"] == pytest.approx(10 * rows["heat pump"]["capacity"])

    by_bus = results(
        "get_analysis", metric="energy_balance", group_by="bus", components=PLANT
    )
    assert balance(by_bus) == {"Berlin": -800, "Berlin heat": 2400}
    dispatch = results("get_dispatch", components=PLANT, bus_carrier="heat")
    assert dispatch["bus_carriers"] == ["AC", "heat"]
    assert [(a["label"], round(a["mean"])) for a in dispatch["supply"]] == [
        ("heat outlet", 100)
    ]


def test_all_parts_are_behind_it(results: Any, session: Session) -> None:
    found = results("find_result_components", components=PLANT)
    assert {ref["name"] for ref in found} == {
        "Plant pump",
        "Plant outlet",
        "Plant tank",
    }
    found = results(
        "find_result_components",
        metric="energy_balance",
        groups={"composite": ["Plant"]},
    )
    assert {(r["type"], r["name"]) for r in found} == set(
        groups.instances(session.network)["Plant"][1]
    )


def test_composites_can_be_compared(results: Any) -> None:
    where = {"bus_carrier": ["AC"]}
    found = results(
        "get_analysis", metric="energy_balance", group_by="composite", where=where
    )
    assert balance(found)["Plant"] == -800
    supply = results("get_analysis", metric="supply", group_by="composite")
    assert balance(supply)["Plant"] == 2400
    # Its parts are rated for different things.
    with pytest.raises(Exception, match="no common 'capacity'"):
        results("get_analysis", metric="capacity", group_by="composite")


def test_what_is_connected_to_the_inside_counts(call: Any, session: Session) -> None:
    n = session.network
    n.add("Load", "Refuelling", bus="Hamburg storage h2", p_set=10)
    call("optimize")
    call.wait_for_run()
    storage = [{"type": "Composite", "name": "Hamburg storage"}]
    found = call(
        "get_analysis",
        metric="energy_balance",
        group_by="bus_carrier",
        components=storage,
    )
    assert balance(found)["hydrogen"] == 240


WIND_FARM = """
name: wind_farm
description: wind turbines with their own transformer
parameters: {grid: null}
components:
  Bus:
    low: {carrier: AC}
  Generator:
    turbines: {bus: "@low", carrier: wind, p_nom: 50}
  Transformer:
    trafo: {bus0: "@low", bus1: $grid, s_nom: 100, x: 0.1}
"""


def test_a_transformer_brings_what_the_composite_supplies(call: Any) -> None:
    call("define_composite", definition=WIND_FARM)
    call("edit_composite", type="wind_farm", name="Farm", values={"grid": "Berlin"})
    call("optimize")
    call.wait_for_run()
    farm = [{"type": "Composite", "name": "Farm"}]

    def total(**about: Any) -> dict[str, float]:
        return balance(call("get_analysis", **about))

    for metric in ("energy_balance", "supply"):
        by_bus = total(metric=metric, group_by="bus", components=farm)
        assert by_bus == {"Berlin": 1200}
        assert total(metric=metric, group_by="composite")["Farm"] == 1200
        where = {"composite": ["Farm"]}
        assert total(metric=metric, group_by="bus", where=where) == by_bus
    supplied = call("get_statistics", components=farm)["carriers"]
    assert {r["type"]: r["supplied"] for r in supplied}["Transformer"] == (
        pytest.approx(1200, abs=0.1)
    )
    found = call("get_dispatch", components=farm)
    assert found["bus_carriers"] == ["AC"]
    assert [round(a["mean"]) for a in found["supply"]] == [50]
    call("show_overview", components=farm, view="components", type="Transformer")
    # On their own, transformers only pass on what others supply.
    assert "Transformer" not in total(metric="supply", group_by="type")


def test_the_filter_counts_like_the_selection(results: Any) -> None:
    about = {"metric": "energy_balance", "group_by": "carrier"}
    chosen = results("get_analysis", components=PLANT, **about)
    filtered = results("get_analysis", where={"composite": ["Plant"]}, **about)
    assert balance(filtered) == balance(chosen) and len(balance(chosen)) == 2


def test_views_follow_a_whole_composite(results: Any, session: Session) -> None:
    results("select", groups=[{"group": "composite", "label": "Plant"}])
    results("show_overview", view="components", type="Store")
    shown = as_shown(session, session.chosen)
    assert results("get_dispatch", components=shown)["bus_carriers"] == ["AC", "heat"]
    results("show_statistics", metric="energy_balance")
    # The members of a group are no composite, also if they are all of its parts.
    results("select", groups=[{"group": "bus_carrier", "label": "hydrogen"}])
    shown = as_shown(session, session.chosen)
    assert results("get_dispatch", components=shown)["bus_carriers"] == ["hydrogen"]
    with pytest.raises(Exception, match="Nothing selected is of the type Generator"):
        results("show_overview", view="components", type="Generator")

    results("select", components=[])
    results("show_overview", components=PLANT)
    assert session.chosen["selected_groups"] == [
        {"group": "composite", "label": "Plant"}
    ]
    assert len(session.selection) == 4
    with pytest.raises(Exception, match="no composite 'Nope'"):
        results("show_overview", components=[{"type": "Composite", "name": "Nope"}])


def test_what_each_composite_gives_and_takes(results: Any) -> None:
    def plant(found: Any) -> dict[str, tuple[Any, str]]:
        return {
            e["bus"]: (pytest.approx(e["amount"], abs=0.1), e["unit"])
            for e in found["exchanges"]
            if e["composite"] == "Plant"
        }

    whole = plant(results("get_results"))
    assert whole == {"Berlin": (-800, "MWh"), "Berlin heat": (2400, "MWh")}
    now = plant(results("get_snapshot", index=3))
    assert now["Berlin heat"] == (100, "MW")
    assert set(now) == {"Berlin", "Berlin heat"}


def test_a_type_is_compared_filtered_and_selected(
    results: Any, session: Session
) -> None:
    about = {"metric": "energy_balance"}
    storage = [{"type": "Composite", "name": "Hamburg storage"}]
    alone = results("get_analysis", components=storage, group_by="composite", **about)
    kinds = results("get_analysis", group_by="composite_type", **about)
    assert balance(kinds) == {
        "heat_plant": 1600,
        "hydrogen_storage": alone["groups"][0]["total"],
    }
    where = {"composite_type": ["heat_plant"]}
    filtered = results("get_analysis", where=where, **about)
    assert balance(filtered) == balance(
        results("get_analysis", components=PLANT, **about)
    )
    with pytest.raises(Exception, match="no common 'capacity'"):
        results("get_analysis", metric="capacity", group_by="composite_type")

    choices = results("get_analysis_choices")["groupings"]
    # The tags of the buses inside are no regions.
    assert "composite_member" not in {each["key"] for each in choices}
    (kind,) = [each for each in choices if each["key"] == "composite_type"]
    assert not kind["is_place"]
    assert [v["key"] for v in kind["values"]] == ["heat_plant", "hydrogen_storage"]

    behind = results("find_result_components", groups=where, **about)
    assert {(r["type"], r["name"]) for r in behind} == set(
        groups.instances(session.network)["Plant"][1]
    )
    results("select", groups=[{"group": "composite_type", "label": "heat_plant"}])
    shown = as_shown(session, session.chosen)
    assert [ref.model_dump() for ref in shown] == PLANT


def test_several_composites_are_compared_by_default(
    results: Any, session: Session
) -> None:
    known = [facts(session.results)]
    composites = [*PLANT, {"type": "Composite", "name": "Hamburg storage"}]
    refs = [Shown(**ref) for ref in composites]
    load = Shown(type="Load", name="Heating")
    assert default_group(known, "energy_balance", refs) == "composite"
    assert default_group(known, "energy_balance", refs[:1]) == "carrier"
    assert default_group(known, "energy_balance", [*refs, load]) == "carrier"
    assert default_group(known, "capacity", refs) == "carrier"
    about = {"metric": "energy_balance", "components": composites}
    results("show_statistics", **about)
    results("show_statistics", **about, split_by="composite")
    with pytest.raises(Exception, match="must differ"):
        results("show_statistics", **about, group_by="composite", split_by="composite")


def test_results_can_be_older_than_the_composites(call: Any) -> None:
    storage = [{"type": "Store", "name": "Hamburg storage tank"}]
    call.confirm(call("delete_components", components=storage))
    call("optimize")
    call.wait_for_run()
    new = []
    for name in ("a", "b"):
        values = {"bus": "Munich", "min_hours": 20}
        call("edit_composite", type="hydrogen_storage", name=name, values=values)
        new.append({"type": "Composite", "name": name})
    call("show_statistics", metric="energy_balance", components=new)
