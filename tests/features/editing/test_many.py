"""Edits of many components in one call."""

import time
from typing import Any

import numpy as np
import pandas as pd
import pytest

from gridduet.core import grid, where
from gridduet.core.grid import ActionError
from gridduet.core.session import Session


def find(session: Session, type_: Any, **wanted: Any) -> set[str]:
    return set(where.find(session.network, type_, wanted))


@pytest.fixture
def countries(call: Any, session: Session) -> Any:
    """Two countries, and a group for them."""
    names = list(session.network.buses.index)
    labels = {name: "A" if k < 3 else "B" for k, name in enumerate(names)}
    session.network.buses["country"] = pd.Series(labels)
    return labels


def test_find_by_attribute_and_name(session: Session) -> None:
    n = session.network
    table = n.generators
    wind = table[table.carrier == "wind"]
    assert find(session, "Generator", carrier="wind") == set(wind.index)
    both = table[table.carrier.isin(["wind", "gas"])]
    assert find(session, "Generator", carrier=["wind", "gas"]) == set(both.index)
    assert find(session, "Generator", name="Hamburg*") == {
        name for name in table.index if name.startswith("Hamburg")
    }
    middle, most = table.p_nom.median(), table.p_nom.max()
    large = table[(table.p_nom >= middle) & (table.p_nom < most)]
    limits = where.Range(min=middle, max=most - 1)
    assert find(session, "Generator", p_nom=limits) == set(large.index)
    fixed = table[~table.p_nom_extendable.astype(bool)]
    assert find(session, "Generator", p_nom_extendable=False) == set(fixed.index)
    assert find(session, "Generator", p_nom_max="inf") == set(
        table.index[table.p_nom_max == float("inf")]
    )


@pytest.mark.parametrize("as_group", [False, True])
def test_find_by_what_only_the_buses_have(
    call: Any, session: Session, countries: Any, as_group: bool
) -> None:
    if as_group:
        call("edit_group", name="country")
    n = session.network
    at_a = {g for g, bus in n.generators.bus.items() if countries.get(bus) == "A"}
    assert find(session, "Generator", country="A") == at_a
    # A line is in a country if both of its ends are.
    ends = zip(n.lines.index, n.lines.bus0, n.lines.bus1, strict=True)
    inside = {x for x, a, b in ends if countries[a] == countries[b] == "A"}
    assert inside
    assert find(session, "Line", country="A") == inside


def test_find_by_the_energy_carrier(session: Session) -> None:
    n = session.network
    hydrogen = n.buses.index[n.buses.carrier == "hydrogen"]
    ends = n.links.bus0.isin(hydrogen) | n.links.bus1.isin(hydrogen)
    assert ends.any()
    found = find(session, "Link", bus_carrier="hydrogen")
    assert found == set(n.links.index[ends])
    link = n.links.index[0]
    assert link in find(session, "Link", bus=n.links.bus1[link])


@pytest.mark.parametrize(
    ("wanted", "message"),
    [
        ({"carrier": "wnd"}, "no Generator with carrier 'wnd'"),
        # One wrong name in a list is a typo as well.
        ({"carrier": ["wind", "slar"]}, "no Generator with carrier 'slar'"),
        ({"nothing": 1}, "has no 'nothing'"),
        ({"v_nom": 380}, "has no 'v_nom'"),
        ({"p_max_pu": 1}, "can change over time"),
        ({"carrier": "wind", "p_nom": -1}, "no Generator with carrier 'wind' and"),
    ],
)
def test_what_does_not_fit_is_refused(call: Any, wanted: Any, message: str) -> None:
    with pytest.raises(ActionError, match=message):
        call(
            "change_many",
            type="Generator",
            attribute="p_nom",
            change="set",
            value=1,
            where=wanted,
        )


def test_change_and_read_what_fits(call: Any, session: Session) -> None:
    before = session.network.generators.p_nom.copy()
    wind = session.network.generators.carrier == "wind"
    arguments = {
        "type": "Generator",
        "attribute": "p_nom",
        "where": {"carrier": "wind"},
    }
    changed = call("change_many", change="multiply", value=2, **arguments)
    assert changed == {"changed": wind.sum()}
    now = session.network.generators.p_nom
    assert (now[wind] == 2 * before[wind]).all()
    assert (now[~wind] == before[~wind]).all()
    assert session.undo_steps[-1].summary == (
        "Multiply p_nom of all generators with carrier 'wind': 2"
    )
    read = call("get_components", type="Generator", where={"carrier": "wind"})
    assert read["total"] == wind.sum()
    with pytest.raises(ActionError, match="either `names` or `where`"):
        call("change_many", change="add", value=2, names=["x"], **arguments)
    with pytest.raises(ActionError, match="Give the `type`"):
        call("get_components", where={"carrier": "wind"})


def test_group_and_delete_what_fits(
    call: Any, session: Session, countries: Any
) -> None:
    call("edit_group", name="region", labels={"south": {}})
    some = {"type": "Bus", "where": {"country": "A"}}
    done = call("assign_group", group="region", all_of=[some], label="south")
    expected = {bus for bus, country in countries.items() if country == "A"}
    assert done["assigned"] == len(expected)
    assert find(session, "Bus", region="south") == expected

    wind = {"type": "Generator", "where": {"carrier": "wind"}}
    names = find(session, "Generator", carrier="wind")
    waiting = call("delete_components", all_of=[wind])
    assert all(name in waiting["reason"] for name in sorted(names)[:5])
    assert names <= call.names("Generator")
    assert set(call.confirm(waiting)["deleted"]) == names
    assert not names & call.names("Generator")
    with pytest.raises(ActionError, match="Give `components` or `all_of`"):
        call("delete_components")


def test_create_at_each_bus(call: Any, session: Session, countries: Any) -> None:
    here = {"country": "A"}
    bus = {
        "type": "Bus",
        "name": "{bus} heat",
        "values": {"carrier": "heat"},
        "for_each_bus": here,
    }
    plant = {
        "type": "Generator",
        "name": "{bus} pump",
        "values": {"bus": "{bus} heat", "p_nom": 5},
        "for_each_bus": here,
    }
    # The order does not matter.
    created = call("create_components", components=[plant, bus])["created"]
    n = session.network
    chosen = [bus for bus, country in countries.items() if country == "A"]
    assert set(created) == {f"{b} {x}" for b in chosen for x in ("heat", "pump")}
    for name in chosen:
        assert n.generators.bus[f"{name} pump"] == f"{name} heat"
        place = n.buses.loc[f"{name} heat", ["x", "y"]]
        assert list(place) == list(n.buses.loc[name, ["x", "y"]])
    assert "one for each bus with country 'A'" in session.undo_steps[-1].summary
    with pytest.raises(ActionError, match="the name needs"):
        call("create_components", components=[bus | {"name": "heat"}])


@pytest.mark.parametrize("scenarios", [False, True])
def test_new_ones_can_be_like_each_other(
    call: Any, session: Session, scenarios: bool
) -> None:
    if scenarios:
        call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    old = next(iter(grid.read(session.inputs, "Generator", ["Hamburg wind"], True)))
    series = [k / 100 for k in range(len(session.network.snapshots))]

    def new(name: str, like: str | None, **values: Any) -> Any:
        values = {"bus": "Berlin"} | values
        return {"type": "Generator", "name": name, "like": like, "values": values}

    call(
        "create_components",
        components=[
            new("c", "b"),
            new("b", "a", p_nom=3),
            new("a", None, marginal_cost=7, p_max_pu=series),
            new("d", "Hamburg wind"),
            new("e", "Hamburg wind", marginal_cost=9),
        ],
    )
    read = grid.read(session.inputs, "Generator", list("abcde"), True)
    a, b, c, d, e = read
    assert [x["values"]["marginal_cost"] for x in (a, b, c)] == [7, 7, 7]
    assert a["series"] == b["series"] == c["series"] == {"p_max_pu": series}
    # The size is its own.
    assert b["values"]["p_nom"] == 3
    assert "p_nom" not in c["values"]
    assert d["series"] == e["series"] == old["series"]
    assert e["values"]["marginal_cost"] == 9
    assert d["values"]["carrier"] == "wind"
    with pytest.raises(ActionError, match="like another one of the new"):
        call("create_components", components=[new("x", "y"), new("y", "x")])
    with pytest.raises(ActionError, match="'z' already exists"):
        call("create_components", components=[new("z", None), new("z", None)])
    assert "z" not in find(session, "Generator", name="*")


def test_rename_many(call: Any, session: Session) -> None:
    call("select", components=[{"type": "Bus", "name": "Berlin"}])
    buses = list(session.network.buses.index)
    ends = list(session.network.lines.bus0)
    pairs = [{"type": "Bus", "name": x, "new_name": f"{x} AC"} for x in buses]
    call("update_components", components=pairs)
    assert list(session.network.buses.index) == [f"{x} AC" for x in buses]
    assert list(session.network.lines.bus0) == [f"{x} AC" for x in ends]
    assert session.selection == [{"type": "Bus", "name": "Berlin AC"}]
    # One gets the name that another one had before.
    chain = [
        {"type": "Bus", "name": "Berlin AC", "new_name": "B"},
        {"type": "Bus", "name": "Munich AC", "new_name": "Berlin AC"},
    ]
    call("update_components", components=chain)
    assert {"B", "Berlin AC"} <= call.names("Bus")
    assert "Munich AC" not in call.names("Bus")
    same = [
        {"type": "Bus", "name": name, "new_name": "same"} for name in ("B", "Berlin AC")
    ]
    twice = [{"type": "Bus", "name": "B", "new_name": new} for new in ("x", "y")]
    with pytest.raises(ActionError, match="two new names"):
        call("update_components", components=twice)
    with pytest.raises(ActionError, match="'same' already exists"):
        call("update_components", components=same)
    assert "B" in call.names("Bus")


@pytest.mark.parametrize("scenarios", [False, True])
def test_many_composites_at_once(
    call: Any, session: Session, countries: Any, scenarios: bool
) -> None:
    if scenarios:
        call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    kind = "hydrogen_storage"

    def composites() -> dict[str, Any]:
        types = call("get_groups")["composite_types"]
        found = next(t for t in types if t["name"] == kind)["composites"]
        return {c["name"]: c for c in found}

    parameters = next(iter(composites().values()))["values"]
    number = next(k for k, v in parameters.items() if isinstance(v, float))
    done = call(
        "edit_composite",
        type=kind,
        name="{bus} H2",
        values={"bus": "{bus}"},
        for_each_bus={"country": "A"},
        more=[
            {"name": "Hamburg storage", "values": {number: 0.5}},
            {"name": "extra", "values": {"bus": "Berlin", number: 0.25}},
        ],
    )
    at_a = [bus for bus, country in countries.items() if country == "A"]
    assert set(done["composites"]) == {
        *(f"{bus} H2" for bus in at_a),
        "Hamburg storage",
        "extra",
    }
    found = composites()
    assert all(found[f"{bus} H2"]["values"]["bus"] == bus for bus in at_a)
    assert found["Hamburg storage"]["values"][number] == 0.5
    assert found["extra"]["values"][number] == 0.25
    twice = [{"name": "extra", "values": {}}]
    with pytest.raises(ActionError, match="there twice"):
        call("edit_composite", type=kind, name="extra", more=twice)


def test_the_agent_proposes_it_in_one_step(call: Any, session: Session) -> None:
    session.preview = True
    wind = {"type": "Generator", "where": {"carrier": "wind"}}
    names = find(session, "Generator", carrier="wind")
    call("change_many", actor="agent", **wind, attribute="p_nom", change="add", value=1)
    call("delete_components", actor="agent", all_of=[wind])
    assert session.proposal is not None
    assert session.proposal.info()["counts"]["removed"] == len(names)
    # Values follow what the human does meanwhile, but only what was shown goes away.
    new = {"type": "Generator", "name": "x", "like": "Hamburg wind"}
    call("create_components", components=[new | {"values": {"bus": "Berlin"}}])
    assert session.proposal.info()["dropped"] == []
    assert session.proposal.info()["counts"]["removed"] == len(names)
    assert session.proposal.info()["counts"]["changed"] == 1


def test_results_are_no_rule(call: Any) -> None:
    """The inputs have 0 for all of them, so each one would fit."""
    call("optimize")
    call.wait_for_run()
    small = {"type": "Generator", "where": {"p_nom_opt": {"max": 1}}}
    with pytest.raises(ActionError, match="'p_nom_opt' is a result"):
        call("delete_components", all_of=[small])


def test_scenarios_that_differ(call: Any, session: Session) -> None:
    call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    gas = {"type": "Generator", "name": "Munich gas", "values": {"marginal_cost": 500}}
    call("update_components", components=[gas], scenario="windy")
    about = {
        "type": "Generator",
        "attribute": "marginal_cost",
        "change": "set",
        "value": 90,
        "where": {"marginal_cost": {"min": 400}},
    }
    with pytest.raises(ActionError, match="differs between the scenarios"):
        call("change_many", **about)
    assert call("change_many", **about, scenario="windy") == {"changed": 1}
    wind = {"where": {"carrier": "wind"}, "value": 1}
    assert call("change_many", **about | wind)["changed"] > 0
    with pytest.raises(ActionError, match="no StorageUnit with carrier"):
        call("get_components", type="StorageUnit", where={"carrier": "battery"})
    with pytest.raises(ActionError, match="carrier 'wnd'"):
        call("change_many", **about | {"where": {"carrier": "wnd"}})


@pytest.mark.parametrize("as_group", [False, True])
def test_a_line_between_countries_is_in_none(
    call: Any, session: Session, countries: Any, as_group: bool
) -> None:
    if as_group:
        call("edit_group", name="country")
    lines = session.network.lines
    ends = zip(lines.index, lines.bus0, lines.bus1, strict=True)
    between = {x for x, a, b in ends if countries[a] != countries[b]}
    assert between
    assert find(session, "Line", country=None) == between
    assert find(session, "Line", country="*") == set(lines.index) - between


def test_blanks_and_ends(session: Session, countries: Any) -> None:
    n = session.network
    name = n.generators.index[0]
    n.generators.loc[name, "bus"] = ""
    assert name not in find(session, "Generator", country=["A", "B"])
    assert name in find(session, "Generator", country=None)
    blank = n.buses.index[0]
    n.buses.loc[blank, "country"] = ""
    assert blank not in find(session, "Bus", country="*")
    between = {
        x
        for x, a, b in zip(n.lines.index, n.lines.bus0, n.lines.bus1, strict=True)
        if {countries[a], countries[b]} == {"A", "B"}
    }
    assert between
    assert not between & find(session, "Line", country=["A", "B"])


def test_only_what_was_confirmed_is_deleted(call: Any, session: Session) -> None:
    every = {"type": "Generator", "where": {"p_nom": {"min": 0}}}
    names = call.names("Generator")
    waiting = call("delete_components", actor="agent", all_of=[every])
    new = {"type": "Generator", "name": "mine", "values": {"bus": "Berlin"}}
    call("create_components", components=[new])
    call.confirm(waiting)
    assert call.names("Generator") == {"mine"}
    assert names


def test_a_sensitivity_of_what_fits(call: Any, session: Session) -> None:
    call(
        "run_sensitivity",
        type="Generator",
        attribute="capital_cost",
        change="multiply",
        values=[1, 2],
        where={"carrier": "wind"},
    )
    batch = session.document.batch
    assert batch is not None
    assert set(batch.setup.names or []) == find(session, "Generator", carrier="wind")
    call.wait_for_run()


def test_edited_composites_are_called_so(call: Any, session: Session) -> None:
    call(
        "edit_composite",
        type="hydrogen_storage",
        name="{bus} storage",
        values={"bus": "{bus}"},
        for_each_bus={"name": "Hamburg"},
    )
    assert session.undo_steps[-1].summary.startswith("Edit hydrogen_storage")


def test_a_thousand_are_fast(call: Any, session: Session) -> None:
    """One by one, creating them took half a minute."""
    names = [f"b{k}" for k in range(1000)]
    places = [
        {"type": "Bus", "name": x, "values": {"x": k % 30, "y": k // 30}}
        for k, x in enumerate(names)
    ]
    wind = {
        "type": "Generator",
        "name": "{bus} wind",
        "like": "Hamburg wind",
        "values": {"bus": "{bus}"},
        "for_each_bus": {"name": "b*"},
    }
    start = time.monotonic()
    call("create_components", components=places)
    call("create_components", components=[wind])
    pairs = [{"type": "Bus", "name": x, "new_name": f"new {x}"} for x in names]
    call("update_components", components=pairs)
    assert time.monotonic() - start < 10
    assert len(find(session, "Generator", bus="new b*")) == 1000


def test_change_by_another_attribute(call: Any, session: Session) -> None:
    lines = session.network.lines
    length, s_nom = lines.length.copy(), lines.s_nom.copy()
    cost = {"type": "Line", "attribute": "capital_cost"}
    call("change_many", **cost, change="set", value=40, times="length")
    assert np.allclose(session.network.lines.capital_cost, 40 * length)
    assert "40 times length" in session.undo_steps[-1].summary
    call("change_many", **cost, change="add", value=1, times="s_nom")
    assert np.allclose(session.network.lines.capital_cost, 40 * length + s_nom)
    for times, message in (("p_set", "no input"), ("bus0", "no input")):
        with pytest.raises(ActionError, match=message):
            call("change_many", **cost, change="set", value=1, times=times)
    with pytest.raises(ActionError, match="must be a number"):
        call("change_many", **cost, change="set", value="inf", times="length")
    with pytest.raises(ActionError, match="over time"):
        call(
            "change_many",
            type="Generator",
            attribute="p_nom",
            change="set",
            value=2,
            times="p_max_pu",
        )


def test_change_by_another_attribute_in_each_scenario(
    call: Any, session: Session
) -> None:
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    change = {"type": "Line", "attribute": "s_nom", "names": ["Hamburg-Berlin"]}
    call("change_many", **change, change="set", value=3000, scenario="high")
    wanted = {**change, "attribute": "s_nom_min"}
    call("change_many", **wanted, change="set", value=0.5, times="s_nom")
    found = session.network.lines.s_nom_min
    assert found["low", "Hamburg-Berlin"] == 750
    assert found["high", "Hamburg-Berlin"] == 1500
    call("change_many", **wanted, change="add", value=1, times="s_nom")
    assert session.network.lines.s_nom_min["high", "Hamburg-Berlin"] == 4500
    # Some attributes must be the same in all scenarios.
    step = {**change, "attribute": "s_nom_mod", "change": "set", "value": 0.5}
    with pytest.raises(ActionError, match="'s_nom' differs"):
        call("change_many", **step, times="s_nom")
    call("change_many", **step, times="length")
    assert (session.network.lines.s_nom_mod.unstack()["Hamburg-Berlin"] == 145).all()


def test_a_series_in_another_scenario_only(call: Any, session: Session) -> None:
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    wind = {"type": "Generator", "names": ["Hamburg wind"], "change": "set"}
    prices = [float(hour) for hour in range(24)]
    call(
        "change_many",
        **wind,
        attribute="marginal_cost",
        value=prices,
        scenario="high",
    )
    wanted = {**wind, "attribute": "capital_cost", "times": "marginal_cost", "value": 2}
    call("change_many", **wanted, scenario="low")
    assert session.network.generators.capital_cost["low", "Hamburg wind"] == 1
    with pytest.raises(ActionError, match="over time"):
        call("change_many", **wanted, scenario="high")


def test_a_series_that_is_not_set_is_no_number(call: Any, session: Session) -> None:
    n = session.network
    n.generators_t.marginal_cost["Hamburg wind"] = np.nan
    wind = {"type": "Generator", "names": ["Hamburg wind"], "change": "set"}
    wanted = {**wind, "attribute": "capital_cost", "times": "marginal_cost"}
    with pytest.raises(ActionError, match="not set everywhere"):
        call("change_many", **wanted, value=2)


def test_zero_and_no_limit_by_another_attribute(call: Any, session: Session) -> None:
    line = {"type": "Line", "attribute": "s_nom_min", "names": ["Hamburg-Berlin"] * 2}
    call("change_many", **line, change="set", value=0, times="s_nom_max")
    call("change_many", **line, change="add", value=1, times="s_nom")
    assert session.network.lines.s_nom_min["Hamburg-Berlin"] == 1500
    with pytest.raises(ActionError, match="no limit"):
        call("change_many", **line, change="add", value=1, times="s_nom_max")
    call("change_many", **line, change="multiply", value=0, times="s_nom_max")
    assert session.network.lines.s_nom_min["Hamburg-Berlin"] == 0


def test_a_series_by_another_attribute(call: Any, session: Session) -> None:
    before = session.network.loads_t.p_set.copy()
    call("change_many", type="Load", attribute="sign", change="set", value=-2)
    load = {"type": "Load", "attribute": "p_set", "names": ["Munich load"]}
    call("change_many", **load, change="multiply", value=-1, times="sign")
    after = session.network.loads_t.p_set
    assert np.allclose(after["Munich load"], 2 * before["Munich load"])
    assert np.allclose(after["Berlin load"], before["Berlin load"])


def test_a_proposal_reads_the_other_attribute_again(
    call: Any, session: Session
) -> None:
    session.preview = True
    line = {"type": "Line", "names": ["Hamburg-Berlin"]}
    wanted = {**line, "attribute": "s_nom_min", "value": 1, "times": "s_nom"}
    call("change_many", actor="agent", **wanted, change="set")
    call("change_many", **line, attribute="s_nom", change="set", value=2000)
    assert session.proposal is not None
    assert session.proposal.network.lines.s_nom_min["Hamburg-Berlin"] == 2000


def test_many_by_another_attribute_are_fast(call: Any, session: Session) -> None:
    names = [f"line {i}" for i in range(1000)]
    ends = {"bus0": "Berlin", "bus1": "Munich", "x": 1}
    session.network.add("Line", names, **ends, length=np.arange(1000) + 0.5)
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    start = time.monotonic()
    change = {"type": "Line", "attribute": "capital_cost", "change": "add"}
    call("change_many", **change, value=2, times="length")
    assert time.monotonic() - start < 15
    assert session.network.lines.capital_cost["high", "line 999"] == 1999


def test_where_a_new_name_goes_is_told(call: Any) -> None:
    bus = {"type": "Bus", "name": "Munich", "values": {"name": "M"}}
    with pytest.raises(ActionError, match="`new_name`"):
        call("update_components", components=[bus])


def test_the_human_reads_what_changes(call: Any, session: Session) -> None:
    new = {
        "type": "Generator",
        "name": "{bus} pv",
        "for_each_bus": {"name": ["Hamburg", "Berlin"]},
        "values": {"bus": "{bus}", "p_nom": 1},
    }
    call("create_components", components=[new])
    summary = session.undo_steps[-1].summary
    assert "'Hamburg pv' and 1 more, one for each bus" in summary
    renamed = {"type": "Bus", "name": "Munich", "new_name": "München"}
    call("update_components", components=[renamed])
    assert session.undo_steps[-1].summary == "Rename Bus 'Munich' to 'München'"
    call(
        "update_components",
        components=[
            {**renamed, "name": "München", "new_name": "M", "values": {"x": 1}}
        ],
    )
    assert session.undo_steps[-1].summary == (
        "Edit Bus 'München'. Rename Bus 'München' to 'M'"
    )


@pytest.mark.parametrize("scenarios", [False, True])
def test_a_generator_for_the_highest_demand_of_each_bus(
    call: Any, session: Session, scenarios: bool
) -> None:
    n = session.network
    demand = n.get_switchable_as_dense("Load", "p_set")
    peaks = demand.T.groupby(n.loads.bus).sum().max(axis=1)
    call(
        "create_components",
        components=[
            {"type": "Bus", "name": "empty", "values": {"x": 9, "y": 51}},
            {
                "type": "Load",
                "name": "second",
                "values": {"bus": "Berlin", "p_set": 1000},
            },
        ],
    )
    peaks["Berlin"] += 1000
    if scenarios:
        call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    unmet = {
        "type": "Generator",
        "name": "{bus} unmet",
        "values": {"bus": "{bus}", "p_nom": "{peak_demand}", "marginal_cost": 1e4},
        "for_each_bus": {"name": "*"},
    }
    created = call("create_components", components=[unmet])["created"]
    assert set(created) == {f"{bus} unmet" for bus in peaks.index}
    sizes = session.inputs.generators.p_nom[created]
    for bus, peak in peaks.items():
        size = np.unique(sizes.filter(like=f"{bus} unmet"))
        assert len(size) == 1
        assert peak <= size[0] < peak + 1
    with pytest.raises(ActionError, match="None of these buses has a load"):
        alone = unmet | {"for_each_bus": {"name": "empty"}}
        call("create_components", components=[alone])
