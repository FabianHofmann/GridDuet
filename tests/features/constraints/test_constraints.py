from pathlib import Path
from typing import Any

import pypsa
import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session
from pypsa_gui.features.constraints.examples import examples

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
    call("show_constraints", actor="agent", override="budget")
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
    call("show_constraints", search="ramp")
    with pytest.raises(ActionError):
        call("show_constraints", override="nothing")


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
