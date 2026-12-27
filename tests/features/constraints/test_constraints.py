from pathlib import Path
from typing import Any

import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.constraints.examples import examples

LIMIT = """
constraints:
  gas_limit:
    description: gas runs little
    dims: [scenario, generator, snapshot]
    where: generator == 'Cologne lignite'
    expression: generators_p <= 500
"""
BUDGET = """
parameters:
  generators_budget:
    description: most energy
    dims: [generator]
    missing: absent
constraints:
  generators_within_budget:
    description: keep to it
    dims: [scenario, generator]
    expression: sum(generators_p, over=snapshot) <= generators_budget
"""
VALUES = {"name": "budget", "values": {"generators_budget": {"Cologne lignite": 9000}}}


def solve(call: Any, session: Session) -> pypsa.Network:
    call("optimize")
    call.wait_for_run()
    assert session.run and session.run.status == "solved", session.run
    assert session.solved is not None
    return session.solved


def test_a_constraint_is_added_changed_and_removed(call: Any, session: Session) -> None:
    free = solve(call, session).generators_t.p["Cologne lignite"].max()
    assert free > 1000
    added = call("set_override", name="limit", definition=LIMIT)
    assert added["effects"] == [
        {"kind": "constraints", "key": "gas_limit", "effect": "adds"}
    ]
    assert solve(call, session).generators_t.p["Cologne lignite"].max() <= 500.01
    with pytest.raises(ActionError, match="already"):
        call("set_override", name="limit", definition=LIMIT)
    other = LIMIT.replace("500", "800")
    call("set_override", name="limit", definition=other, replace=True)
    assert solve(call, session).generators_t.p["Cologne lignite"].max() > 700
    call("remove_override", name="limit")
    assert call("get_overrides")["overrides"] == []
    call("undo")
    assert [o["name"] for o in call("get_overrides")["overrides"]] == ["limit"]
    with pytest.raises(ActionError, match="no custom constraint"):
        call("remove_override", name="other")


def test_every_example_can_be_optimized(call: Any, session: Session) -> None:
    given = call("get_overrides")["examples"]
    assert len(given) == 6
    for example in given:
        arguments = {k: example[k] for k in ("name", "definition")}
        shown = call("set_override", **arguments)
        assert shown["effects"]
        for parameter in shown["parameters"]:
            values = {parameter["name"]: {"Munich gas": 100}}
            call("set_override", name=example["name"], values=values)
        solve(call, session)
        call("remove_override", name=example["name"])


@pytest.mark.parametrize("label", ["it's", 'a "b"', "a: b", "back\\slash", "Öl 1"])
def test_examples_quote_the_names_of_the_network(label: str) -> None:
    n = pypsa.Network()
    n.add("Carrier", label)
    n.add("Bus", "bus")
    n.add("Generator", "other", bus="bus", p_nom=1000, marginal_cost=50)
    n.add("Generator", label, bus="bus", carrier=label, p_nom=1000, marginal_cost=1)
    n.add("Load", "load", bus="bus", p_set=800)
    for example in examples(n):
        n.optimize.overrides.register(example["definition"], name=example["name"])
    assert n.optimize(log_to_console=False)[0] == "ok"
    # A name that matches nothing would limit nothing.
    assert n.generators_t.p.loc["now", label] == pytest.approx(500)


def test_examples_exist_without_generators(call: Any) -> None:
    call("new_network")
    for example in call("get_overrides")["examples"]:
        arguments = {k: example[k] for k in ("name", "definition")}
        call("set_override", **arguments)


def test_components_have_values_of_their_own(call: Any, session: Session) -> None:
    (own,) = call("set_override", name="budget", definition=BUDGET)["parameters"]
    assert (own["type"], own["kind"], own["values"]) == ("Generator", "number", {})
    call("set_override", **VALUES)
    (shown,) = call("get_overrides")["overrides"]
    assert shown["parameters"][0]["values"] == {"Cologne lignite": 9000}
    made = solve(call, session).generators_t.p.sum()
    assert made["Cologne lignite"] <= 9000.1
    assert made["Berlin lignite"] > 9000
    # A new component has none.
    new = {"type": "Generator", "name": "New", "values": {"bus": "Berlin"}}
    call("create_components", components=[new])
    call("save_network", path="own.nc")
    call("load_network", path="own.nc")
    (shown,) = call("get_overrides")["overrides"]
    assert shown["parameters"][0]["values"] == {"Cologne lignite": 9000}
    empty = {"generators_budget": {"Cologne lignite": None}}
    call("set_override", name="budget", values=empty)
    (shown,) = call("get_overrides")["overrides"]
    assert shown["parameters"][0]["values"] == {}


def test_wrong_values(call: Any) -> None:
    call("set_override", name="budget", definition=BUDGET)
    for wrong in (
        {"generators_p_nom": {"Munich gas": 1}},
        {"generators_budget": {"nobody": 1}},
        {"generators_budget": {"Munich gas": "much"}},
        {"generators_budget": {"Munich gas": "inf"}},
        {},
    ):
        with pytest.raises(ActionError):
            call("set_override", name="budget", values=wrong)
    with pytest.raises(ActionError, match="no custom constraint"):
        call("set_override", **VALUES | {"name": "other"})


def test_definition_and_values_at_once(call: Any) -> None:
    (own,) = call("set_override", definition=BUDGET, **VALUES)["parameters"]
    assert own["values"] == {"Cologne lignite": 9000}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("a: [", "no valid YAML"),
        ("", "needs a section"),
        ("constraints: [a]", "at least one entry"),
        ("constraints: {}", "at least one entry"),
        ("constraint: {a: {}}", "Did you mean 'constraints'"),
        ("constraints: {generators_ramp_limit_upp: null}", "generators_ramp_limit_up"),
        (
            LIMIT.replace("generators_p ", "generator_p "),
            "Did you mean generators_p[,?]",
        ),
    ],
)
def test_wrong_definitions(call: Any, text: str, message: str) -> None:
    with pytest.raises(ActionError, match=message) as error:
        call("set_override", name="wrong", definition=text)
    assert len(str(error.value)) < 1000
    assert call("get_overrides")["overrides"] == []


def test_no_file_is_read(call: Any, tmp_path: Path) -> None:
    file = tmp_path / "secret.yaml"
    file.write_text(LIMIT)
    with pytest.raises(ActionError):
        call("set_override", name="secret", definition=str(file))


def test_the_human_sees_proposed_constraints(call: Any, session: Session) -> None:
    session.preview = True
    call("set_override", actor="agent", name="budget", definition=BUDGET)
    call("set_override", actor="agent", **VALUES)
    assert list(session.network.optimize.overrides) == []
    assert session.proposal
    assert session.proposal.info()["parts"] == [
        "New custom constraint budget",
        "Other values of generators_budget",
    ]
    (shown,) = call("get_proposal")["overrides"]
    assert (shown["name"], shown["kind"]) == ("budget", "added")
    assert "generators_within_budget" in shown["definition"]
    call("show_optimization", actor="agent", override="budget")
    call("apply_proposal", version=session.proposal.state_id)
    assert list(session.network.optimize.overrides) == ["budget"]
    call("remove_override", actor="agent", name="budget")
    assert session.proposal
    assert session.proposal.info()["parts"] == ["Without the custom constraint budget"]


def test_a_run_says_what_a_constraint_lacks(call: Any, session: Session) -> None:
    text = BUDGET.replace("    missing: absent\n", "")
    (own,) = call("set_override", name="budget", definition=text)["parameters"]
    assert own["needs_all"]
    call("optimize")
    call.wait_for_run()
    assert session.run
    assert "custom constraints budget" in session.run.message
    assert "generators_budget" in session.run.message
    call("undo")
    tight = LIMIT.replace("<= 500", ">= 99999")
    call("set_override", name="tight", definition=tight)
    call("optimize")
    call.wait_for_run()
    assert "infeasible" in session.run.message
    assert "tight" in session.run.message


def test_the_formulation_can_be_searched(call: Any) -> None:
    call("set_override", name="limit", definition=LIMIT)
    first = call("get_formulation", search="generators_p", kind="variables")
    assert first["entries"][0]["key"] == "generators_p"
    (own,) = call("get_formulation", search="gas_limit")["entries"]
    assert (own["origin"], own["source"]) == ("override", "limit")
    assert "expression: generators_p <= 500" in own["definition"]
    found = call("get_formulation", search="ramp up", kind="constraints", limit=2)
    assert len(found["entries"]) == 2 < found["total"]
    (objective,) = call("get_formulation", kind="objective")["entries"]
    assert "total_cost" in objective["definition"]
    call("show_optimization", search="ramp")
    with pytest.raises(ActionError):
        call("show_optimization", override="nothing")


def test_values_count_in_all_scenarios(call: Any, session: Session) -> None:
    call(
        "set_scenarios",
        weights={"calm": 0.5, "windy": 0.5},
    )
    call("set_override", name="budget", definition=BUDGET)
    call("set_override", **VALUES)
    made = solve(call, session).generators_t.p.sum()
    for scenario in ("calm", "windy"):
        assert made[scenario, "Cologne lignite"] <= 9000.1


def test_the_human_sees_each_proposed_value(call: Any, session: Session) -> None:
    call("set_override", definition=BUDGET, **VALUES)
    session.preview = True
    new = {"type": "Generator", "name": "New", "values": {"bus": "Berlin"}}
    call("create_components", actor="agent", components=[new])
    values = {"generators_budget": {"Munich gas": 0, "New": 0, "Cologne lignite": 1}}
    call("set_override", actor="agent", name="budget", values=values)
    shown = {
        v["component"]: (v["before"], v["after"])
        for v in call("get_proposal")["override_values"]
    }
    assert shown == {
        "Cologne lignite": (9000, 1),
        "Munich gas": (None, 0),
        "New": (None, 0),
    }


def test_the_human_sees_another_order(call: Any, session: Session) -> None:
    for name, limit in (("a", "500"), ("b", "800")):
        text = LIMIT.replace("gas_limit", name).replace("500", limit)
        call("set_override", name=name, definition=text)
    first = call("get_overrides")["overrides"][0]["definition"]
    session.preview = True
    call("remove_override", actor="agent", name="a")
    call("set_override", actor="agent", name="a", definition=first)
    assert session.proposal
    parts = session.proposal.info()["parts"]
    assert parts == ["Other order of the custom constraints"]


def test_outdated_constraints_can_be_repaired(call: Any, session: Session) -> None:
    for way in ("up", "down"):
        text = f"constraints: {{generators_ramp_limit_{way}: {{where: 'False'}}}}"
        call("set_override", name=way, definition=text)
    stored = session.network._registries["overrides"]
    for name in ("up", "down"):
        # As after an update of PyPSA.
        edits = stored[name]["edits"]
        stored[name]["edits"] = dict.fromkeys(edits, "old")
    found = call("get_overrides")
    assert found["problem"]
    assert call("get_formulation", search="generators_p")["total"] > 0
    first = found["overrides"][0]
    arguments = {k: first[k] for k in ("name", "definition")}
    call("set_override", **arguments, replace=True)
    repaired = call("get_overrides")
    assert repaired["problem"] is None
    assert [o["name"] for o in repaired["overrides"]] == ["up", "down"]


def test_values_keep_their_kind_in_a_file(call: Any) -> None:
    text = """
parameters:
  generators_banned: {description: x, dims: [generator], dtype: bool, missing: false}
  generators_rank: {description: x, dims: [generator], dtype: int, missing: 0}
constraints:
  ban:
    description: x
    dims: [scenario, generator, snapshot]
    where: generators_banned AND generators_rank > 1
    expression: generators_p <= 0
"""
    given = {
        "generators_banned": {"Munich gas": True},
        "generators_rank": {"Munich gas": 5},
    }
    call("set_override", name="ban", definition=text, values=given)
    call("save_network", path="kinds.nc")
    call("load_network", path="kinds.nc")
    (shown,) = call("get_overrides")["overrides"]
    banned, rank = (p["values"]["Munich gas"] for p in shown["parameters"])
    assert banned is True
    assert (rank, type(rank)) == (5, int)


def test_columns_with_another_meaning_are_left_alone(call: Any) -> None:
    text = """
parameters:
  generators_composite: {description: x, dims: [generator], dtype: str, missing: absent}
"""
    assert call("set_override", name="tags", definition=text)["parameters"] == []
