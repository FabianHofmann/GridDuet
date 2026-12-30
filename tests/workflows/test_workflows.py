"""The prototype for PyPSA, without the application."""

import math
from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest

from pypsa_workflows import Handover, Stage, StageFailed, Workflow, apply_handover

EXPAND_THEN_DISPATCH = """
stages:
  - name: expansion
  - name: dispatch
    handover: {p_nom: set, s_nom: set, e_nom: set}
"""


@pytest.fixture
def n() -> pypsa.Network:
    n = pypsa.Network()
    n.set_snapshots(pd.date_range("2030-01-01", periods=4, freq="h"))
    n.add("Bus", ["a", "b"], v_nom=380)
    n.add("Line", "ab", bus0="a", bus1="b", x=1, r=0.1, s_nom_extendable=True)
    n.c.lines.static["capital_cost"] = 1.0
    demand = pd.Series([10.0, 20, 30, 40], n.snapshots)
    n.add("Load", "town", bus="b", p_set=demand)
    plant: dict[str, Any] = {"p_nom_extendable": True, "bus": "a"}
    n.add("Generator", "gas", capital_cost=10, marginal_cost=50, **plant)
    n.add("Generator", "coal", capital_cost=60, marginal_cost=20, **plant)
    n.add("Generator", "future", capital_cost=1, active=False, **plant)
    n.add("Generator", "old", bus="b", p_nom=5, marginal_cost=90)
    n.add("Generator", "shedding", bus="b", p_nom=1e4, marginal_cost=1e4, active=False)
    return n


def solve(n: pypsa.Network, **options: Any) -> pypsa.Network:
    assert n.optimize(log_to_console=False, **options)[0] == "ok"
    return n


def test_capacities_become_set_points_only_where_they_were_optimised(
    n: pypsa.Network,
) -> None:
    apply_handover(solve(n), Handover(p_nom="set", s_nom="min"))
    gens = n.c.generators.static
    assert gens.p_nom_set["gas"] == gens.p_nom_opt["gas"]
    assert gens.p_nom_set[["future", "old", "shedding"]].isna().all()
    assert gens.p_nom_extendable[["gas", "coal", "future"]].all()
    assert n.c.lines.static.s_nom_min["ab"] == n.c.lines.static.s_nom_opt["ab"]


def test_series_leave_loads_and_unsolved_snapshots_alone(n: pypsa.Network) -> None:
    n.c.generators.static.loc["old", "p_set"] = 1.0
    solve(n, snapshots=n.snapshots[:2])
    demand = n.c.loads.dynamic.p_set.copy()
    apply_handover(n, Handover(p="set"))
    given, found = n.c.generators.dynamic.p_set, n.c.generators.dynamic.p
    pd.testing.assert_frame_equal(n.c.loads.dynamic.p_set, demand)
    assert given["gas"].iloc[:2].tolist() == found["gas"].iloc[:2].tolist()
    assert given["gas"].iloc[2:].isna().all()
    assert given["old"].iloc[2:].tolist() == [1.0, 1.0]
    assert "future" not in given
    # They are copies: a later run must not change them.
    n.c.generators.dynamic.p.loc[:, "gas"] = -1.0
    assert (given["gas"].iloc[:2] >= 0).all()


def test_links_hand_over_the_dispatch_at_their_first_port(n: pypsa.Network) -> None:
    n.add("Link", "cable", bus0="a", bus1="b", p_nom=5, efficiency=0.5)
    n.remove("Line", "ab")
    n.c.generators.static.loc["shedding", "active"] = True
    apply_handover(solve(n), Handover(p="set", components=["Link"]))
    assert n.c.links.dynamic.p_set["cable"].tolist() == [5.0] * 4
    assert n.c.generators.dynamic.p_set.empty


def test_another_network_must_be_able_to_receive_the_values(n: pypsa.Network) -> None:
    other = n.copy()
    solve(n)
    apply_handover(other, Handover(p_nom="set"), source=n)
    assert other.c.generators.static.p_nom_set["gas"] >= 0
    other.c.generators.static.loc["gas", "p_nom_extendable"] = False
    with pytest.raises(ValueError, match="must be extendable"):
        apply_handover(other, Handover(p_nom="set"), source=n)


@pytest.mark.parametrize(
    ("rules", "message"),
    [
        ({"q": "set"}, "cannot be handed over"),
        ({"p": "min"}, "handed over to set, ref, not min"),
        ({"e_nom": "set", "components": ["Line"]}, "no input 'e_nom_set' of Line"),
        # PyPSA #2289 is not there yet.
        ({"p": "ref"}, "no input 'p_ref'"),
    ],
)
def test_a_rule_that_does_nothing_is_an_error(
    n: pypsa.Network, rules: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        apply_handover(n, Handover.from_dict(rules))


def test_dispatch_keeps_the_capacities_of_the_expansion(n: pypsa.Network) -> None:
    before = n.copy()
    results = Workflow.from_yaml(EXPAND_THEN_DISPATCH).run(n)
    first, second = (results[name].network for name in ("expansion", "dispatch"))
    assert first is not None and second is not None
    assert math.isclose(first.objective, second.objective, rel_tol=1e-9)
    pd.testing.assert_series_equal(
        first.c.generators.static.p_nom_opt, second.c.generators.static.p_nom_opt
    )
    # Neither the network nor an earlier stage gets the changes of a later one.
    assert first.c.generators.static.p_nom_set.isna().all()
    assert not n.is_solved and n.equals(before)


def test_a_failed_stage_stops_only_what_builds_on_it(n: pypsa.Network) -> None:
    fixed = {"p_nom": "set", "s_nom": "set"}
    more = {"Load": {"p_set": 1.3}}
    shed = {"Generator": {"active": {"shedding": True}}}
    workflow = Workflow.from_dict(
        {
            "stages": [
                {"name": "expansion"},
                {"name": "tight", "handover": fixed, "scale": more},
                {"name": "after tight", "run": "power_flow"},
                {
                    "name": "relaxed",
                    "after": "expansion",
                    "handover": fixed,
                    "scale": more,
                    "inputs": shed,
                },
            ]
        }
    )
    results = workflow.run(n)
    status = [result.status for result in results.values()]
    assert status == ["ok", "failed", "skipped", "ok"]
    assert "'tight' has no solution" in results["after tight"].message
    relaxed = results["relaxed"].network
    assert relaxed is not None
    # 52 MW of demand, and capacity for 40 MW from a and 5 MW at b.
    unserved = relaxed.c.generators.dynamic.p["shedding"]
    assert unserved.sum() == pytest.approx(7.0)


def test_expand_on_some_snapshots_and_dispatch_all(n: pypsa.Network) -> None:
    window = {"first": "2030-01-01 02:00", "last": "2030-01-01 03:00"}
    workflow = Workflow.from_dict(
        {
            "stages": [
                {"name": "expansion", "options": {"snapshots": window}},
                {"name": "dispatch", "handover": {"p_nom": "set", "s_nom": "set"}},
            ]
        }
    )
    dispatch = workflow.run(n)["dispatch"].network
    assert dispatch is not None
    supply = dispatch.c.generators.dynamic.p.sum(axis=1)
    np.testing.assert_allclose(supply, [10, 20, 30, 40])


def test_power_flow_uses_the_dispatch(n: pypsa.Network) -> None:
    data = Workflow.from_yaml(EXPAND_THEN_DISPATCH).to_dict()
    flow = {"name": "flow", "run": "power_flow", "handover": {"p": "set"}}
    # Only the snapshots that the stage before has solved have a dispatch.
    data["stages"][1]["options"] = {"snapshots": {"last": "2030-01-01 02:00"}}
    result = Workflow.from_dict({"stages": [*data["stages"], flow]}).run(n)["flow"]
    assert result.message == "Converged in all 3 snapshots"
    assert result.network is not None
    # With losses, unlike in the optimisation.
    assert (result.network.c.lines.dynamic.p0["ab"].iloc[:3].abs() > 5).all()


def test_an_override_holds_for_its_stage_only(n: pypsa.Network) -> None:
    seen: list[Any] = []

    def runner(n: pypsa.Network, stage: Stage, snapshots: pd.Index) -> Any:
        seen.append(list(stage.overrides))
        return "", snapshots

    stages = [Stage("one", overrides=["a.yaml"]), Stage("two")]
    list(Workflow(stages).iterate(n, {"optimize": runner}))
    assert seen == [["a.yaml"], []]


def test_an_external_tool_is_a_runner(n: pypsa.Network) -> None:
    def tool(n: pypsa.Network, stage: Stage, snapshots: pd.Index) -> Any:
        if stage.options["fails"]:
            raise StageFailed("The tool found nothing.")
        return "Done", snapshots

    stages = [
        Stage("good", run="tool", options={"fails": False}),
        Stage("bad", run="tool", options={"fails": True}),
    ]
    results = list(Workflow(stages).iterate(n, {"tool": tool}))
    assert [r.message for r in results] == ["Done", "The tool found nothing."]
    with pytest.raises(ValueError, match="not 'tool'"):
        Workflow(stages).check(n)


def test_values_can_be_constants_and_series(n: pypsa.Network) -> None:
    workflow = Workflow.from_dict(
        {
            "stages": [
                {
                    "name": "one",
                    "inputs": {
                        "Load": {"p_set": {"town": 7}},
                        "Generator": {"p_max_pu": {"gas": [1, 0.5, 1, 1]}},
                    },
                    "scale": {"Generator": {"marginal_cost": {"gas": 2}}},
                }
            ]
        }
    )
    workflow.stages[0].prepare(n)
    assert n.c.loads.static.p_set["town"] == 7 and "town" not in n.c.loads.dynamic.p_set
    assert n.c.generators.dynamic.p_max_pu["gas"].tolist() == [1, 0.5, 1, 1]
    assert n.c.generators.static.marginal_cost[["gas", "coal"]].tolist() == [100, 20]


@pytest.mark.parametrize(
    ("stage", "message"),
    [
        ({"inputs": {"Wind": {"p_nom": 1}}}, "no component 'Wind'"),
        ({"inputs": {"Generator": {"p_nom_opt": 1}}}, "no input 'p_nom_opt'"),
        ({"inputs": {"Generator": {"bus": "b"}}}, "same layout"),
        ({"handover": {"p_nom": "set"}, "scale": {"Generator": {"p_nom_set": 2}}}, "x"),
        ({"run": "magic"}, "not 'magic'"),
        ({"over": 3}, "no 'over'"),
        ({"after": "two"}, "no stage before it"),
        ({"inputs": {"Generator": 3}}, "must map"),
    ],
)
def test_a_recipe_that_does_not_fit_says_why(
    n: pypsa.Network, stage: dict[str, Any], message: str
) -> None:
    message = "both changes 'p_nom_set'" if message == "x" else message
    with pytest.raises(ValueError, match=message):
        Workflow.from_dict(
            {"stages": [{"name": "one"}, {"name": "two", **stage}]}
        ).check(n)


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({"Generator": {"p_nom": {"nuclear": 1}}}, "no Generator 'nuclear'"),
        ({"Generator": {"active": {"gas": 1}}}, "true or false"),
        ({"Generator": {"p_nom": "much"}}, "needs a number"),
        ({"Generator": {"p_nom": {"gas": [1, 2, 3, 4]}}}, "cannot be a time series"),
        ({"Load": {"p_set": {"town": [1, 2]}}}, "needs 4 values, not 2"),
    ],
)
def test_a_value_that_does_not_fit_says_why(
    n: pypsa.Network, inputs: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        Stage("one", inputs=inputs).prepare(n)


def test_a_recipe_survives_yaml(n: pypsa.Network) -> None:
    workflow = Workflow.from_dict(
        {
            "stages": [
                {"name": "a", "options": {"snapshots": {"first": "2030-01-01"}}},
                {"name": "b", "handover": {"p_nom": "min", "components": ["Link"]}},
                {"name": "c", "after": "a", "scale": {"Load": {"p_set": 1.1}}},
            ]
        }
    )
    assert Workflow.from_yaml(workflow.to_yaml()) == workflow


def test_scenarios(n: pypsa.Network) -> None:
    n.set_scenarios({"calm": 0.5, "windy": 0.5})
    results = Workflow.from_yaml(EXPAND_THEN_DISPATCH).run(n)
    dispatch = results["dispatch"].network
    assert dispatch is not None
    given = dispatch.c.generators.static.p_nom_set.xs("gas", level="name")
    assert given.notna().all() and given.nunique() == 1
    # Series, too.
    first = results["expansion"].network
    assert first is not None
    apply_handover(first, Handover(p="set"))
    assert first.c.generators.dynamic.p_set.columns.nlevels == 2


def test_investment_periods(n: pypsa.Network) -> None:
    n.set_investment_periods([2030, 2040])
    n.c.generators.static["build_year"] = 2030
    n.c.generators.static["lifetime"] = 30.0
    results = Workflow.from_yaml(EXPAND_THEN_DISPATCH).run(n)
    assert [result.status for result in results.values()] == ["ok", "ok"]


def test_power_flow_with_a_bus_that_has_no_generator(n: pypsa.Network) -> None:
    n.add("Bus", "hydrogen", carrier="hydrogen")
    n.add("Link", "electrolyser", bus0="b", bus1="hydrogen", p_nom=5, efficiency=0.7)
    n.add("Load", "industry", bus="hydrogen", p_set=1.4)
    before = list(n.c.generators.static.index)
    handover = {"s_nom": "set", "p": "set"}
    flow = {"name": "flow", "run": "power_flow", "handover": handover}
    more = flow | {"name": "more", "after": "plan", "scale": {"Load": {"p_set": 2}}}
    stages = [{"name": "plan"}, flow, more]
    results = Workflow.from_dict({"stages": stages}).run(n)
    assert results["flow"].message == "Converged in all 4 snapshots"
    found = results["flow"].network
    assert found is not None
    assert list(found.c.generators.static.index) == before
    # The losses come on top of the load, and of what the electrolyser takes.
    assert 0 < found.c.generators.dynamic.p.sum(axis=1).sum() - 108 < 0.1
    message = results["more"].message
    assert message.endswith("'hydrogen' is out of balance by up to 1.4 MW")


def test_power_flow_needs_a_dispatch(n: pypsa.Network) -> None:
    stages = [{"name": "plan"}, {"name": "flow", "run": "power_flow"}]
    flow = Workflow.from_dict({"stages": stages}).run(n)["flow"]
    assert (flow.status, "Nothing has a dispatch" in flow.message) == (
        "failed",
        True,
    )


def test_a_day_in_yaml_is_all_of_its_hours(n: pypsa.Network) -> None:
    text = "stages: [{name: a, options: {snapshots: {last: 2030-01-01}}}]"
    result = Workflow.from_yaml(text).run(n)["a"]
    assert result.network is not None
    assert result.network.c.generators.dynamic.p.sum(axis=1).tolist() == [
        10,
        20,
        30,
        40,
    ]


def test_what_a_stage_received_does_not_hold_for_the_next_one(n: pypsa.Network) -> None:
    more = {"scale": {"Load": {"p_set": 1.3}}}
    stages = [
        {"name": "plan"},
        {"name": "kept", "handover": {"p_nom": "set"}},
        {"name": "again"} | more,
        {"name": "least", "after": "kept", "handover": {"p_nom": "min"}} | more,
        {
            "name": "flow",
            "run": "power_flow",
            "after": "kept",
            "handover": {"p": "set"},
        },
        {"name": "after flow"} | more,
    ]
    results = Workflow.from_dict({"stages": stages}).run(n)
    assert {name: r.status for name, r in results.items()} == dict.fromkeys(
        results, "ok"
    )
    found = {name: r.network for name, r in results.items() if r.network is not None}
    capacity = {
        name: each.c.generators.static.p_nom_opt[["gas", "coal"]].sum()
        for name, each in found.items()
    }
    assert capacity["kept"] == pytest.approx(capacity["plan"])
    assert capacity["again"] > capacity["kept"] + 1
    assert capacity["least"] == pytest.approx(capacity["again"])
    assert capacity["after flow"] == pytest.approx(capacity["again"])
    # The result itself says what it was optimised with.
    assert found["kept"].c.generators.static.p_nom_set["gas"] >= 0


def test_a_solved_network_can_be_the_start(n: pypsa.Network) -> None:
    solve(n)
    model = n.model
    assert Workflow.from_yaml("stages: [{name: a}]").run(n)["a"].status == "ok"
    assert n.model is model


def test_a_recipe_names_no_files() -> None:
    for overrides in (["secret.yaml"], "secret.yaml", 5):
        with pytest.raises(ValueError, match="list of mappings"):
            Stage.from_dict({"name": "a", "overrides": overrides})


def flow_of(n: pypsa.Network, **options: Any) -> Any:
    kept: Any = {"s_nom": "set", "p": "set"}
    stage = {"name": "flow", "run": "power_flow", "handover": kept, "options": options}
    first = {"name": "plan", "options": {"snapshots": {"last": "2030-01-01 02:00"}}}
    return Workflow.from_dict({"stages": [first, stage]}).run(n)["flow"]


def test_power_flow_in_grids_without_a_generator(n: pypsa.Network) -> None:
    n.add("Bus", ["c", "d"], v_nom=380)
    n.add("Line", "cd", bus0="c", bus1="d", x=1, r=0.1, s_nom=50)
    n.add("Load", "island", bus="d", p_set=2)
    n.add("Link", "cable", bus0="b", bus1="c", p_nom=9)
    result = flow_of(n)
    assert result.status == "ok"
    # The losses of the island are nowhere produced, but tiny.
    assert result.network.c.lines.dynamic.p0["cd"].iloc[0] == pytest.approx(2, abs=0.01)
    n.c.buses.static.loc[["c", "d"], "carrier"] = "DC"
    result = flow_of(n)
    assert (result.status, "DC grid" in result.message) == ("failed", True)


def test_power_flow_says_what_it_cannot_do(n: pypsa.Network) -> None:
    message = flow_of(n, snapshots={"last": "2030-01-01 03:00"}).message
    assert message.startswith("The stage before has no dispatch at 2030-01-01 03:00")
    flow = Workflow.from_dict({"stages": [{"name": "flow", "run": "power_flow"}]})
    message = flow.run(n)["flow"].message
    assert message.startswith("Nothing has a dispatch at 2030-01-01 00:00:00")
    # Far too much for such a line in the last snapshots.
    n.c.lines.static["x"] = 4000.0
    result = flow_of(n)
    assert result.status == "failed"
    assert "of 3 snapshots only" in result.message
    n.c.lines.static["x"] = 1.0
    n.set_investment_periods([2030, 2040])
    flow = {"name": "flow", "run": "power_flow"}
    result = Workflow.from_dict({"stages": [{"name": "plan"}, flow]}).run(n)["flow"]
    assert "no power flow with investment periods" in result.message


def test_power_flow_has_no_prices_and_no_infinite_slack(n: pypsa.Network) -> None:
    n.add("Generator", "unserved", bus="b", p_nom=math.inf, marginal_cost=1e4)
    demand = n.c.loads.dynamic.p_set
    demand.iloc[0] = 0.0
    result = flow_of(n)
    assert result.status == "ok"
    found = result.network
    assert not found.c.generators.dynamic.p.iloc[:3].isna().any(axis=None)
    assert found.c.generators.dynamic.p["unserved"].abs().max() < 1e-6
    assert found.c.buses.dynamic.marginal_price.isna().all(axis=None)


def test_power_flow_with_only_a_storage(n: pypsa.Network) -> None:
    n.remove("Generator", n.c.generators.static.index)
    n.c.loads.dynamic.p_set = n.c.loads.dynamic.p_set * 0.1
    n.add(
        "StorageUnit",
        "battery",
        bus="a",
        p_nom=99,
        state_of_charge_initial=999,
        max_hours=20,
    )
    n.c.lines.static["s_nom"] = 99.0
    result = flow_of(n)
    assert result.status == "ok"
    assert result.network.c.storage_units.dynamic.p["battery"].iloc[0] > 0
