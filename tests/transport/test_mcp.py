"""What the agent reads: short, but without losing what matters."""

import asyncio
import json
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast

import pytest

from gridduet.core.grid import ActionError
from gridduet.core.registry import ACTIONS, Later
from gridduet.features.optimization.actions import until_done
from gridduet.transport.mcp import AT_ONCE, ActionTool, lean, shorten, write


def ask(server: Any, tool: str, /, **arguments: Any) -> Any:
    async def talk() -> str:
        async with server.agent() as agent:
            answer = await agent.call_tool(tool, arguments)
            return str(answer.content[0].text)

    return json.loads(asyncio.run(talk()))


def test_empty_things_are_left_out_but_not_values_that_are_not_set() -> None:
    change = {"attribute": "p_nom_max", "before": None, "after": 5.0}
    answer = {"a": None, "b": [], "c": "", "d": 0, "e": False, "f": [None], "g": change}
    assert lean(answer) == {"d": 0, "e": False, "f": [None], "g": change}
    assert lean({"values": {"bus": "", "p_set": None}}) == {
        "values": {"bus": "", "p_set": None}
    }


def test_numbers_keep_what_can_be_read() -> None:
    assert write([0.1 + 0.2, 6000.0, 1 / 3, True, float("inf")]) == (
        "[0.3,6000,0.333333333333,true,Infinity]"
    )
    assert write({"name": "München"}) == '{"name":"München"}'


def test_choices_become_one_list() -> None:
    options = [
        {"type": "string", "enum": ["Bus", "Line"]},
        {"type": "string", "const": "Composite"},
        {"type": "null"},
    ]
    assert shorten({"anyOf": options, "default": None}) == {
        "type": "string",
        "enum": ["Bus", "Line", "Composite"],
    }


def test_a_long_list_of_choices_is_there_once(session: Any) -> None:
    about = ActionTool.build(session, ACTIONS["show_statistics"]).parameters
    first, second = (about["properties"][key] for key in ("metric", "second"))
    assert first["$ref"] == second["$ref"]
    assert "two half circles" in second["description"]
    shared = about["$defs"][first["$ref"].removeprefix("#/$defs/")]
    assert {"capacity", "price"} <= set(shared["enum"])
    assert about["required"] == ["metric"]
    # Each reference leads somewhere.
    for action in ACTIONS.values():
        schema = ActionTool.build(session, action).parameters
        for name in re.findall(r"#/\$defs/(\w+)", json.dumps(schema)):
            assert name in schema["$defs"]


def test_the_tools_stay_short(session: Any) -> None:
    sizes = {
        name: len(json.dumps(ActionTool.build(session, action).parameters))
        + len(action.description)
        for name, action in ACTIONS.items()
    }
    assert ACTIONS.keys() >= AT_ONCE
    assert sum(sizes[name] for name in AT_ONCE) < 35_000
    assert sum(sizes.values()) < 125_000
    for name, action in ACTIONS.items():
        assert len(action.description) < 2_048, f"Claude Code cuts {name} off"


def test_the_agent_gets_the_state_without_what_only_the_page_needs(
    server: Any, session: Any, call: Any
) -> None:
    state = ask(server, "get_state")
    assert len(json.dumps(state)) < 1_000
    assert state["network"]["carriers"]["Generator"] == [
        "gas",
        "lignite",
        "solar",
        "wind",
    ]
    assert "networks" not in state and "log" not in state
    call("duplicate_network")
    call("select", components=[{"type": "Bus", "name": "Munich"}])
    state = ask(server, "get_state")
    assert len(state["networks"]) == 2
    assert state["selection"] == [{"type": "Bus", "name": "Munich"}]
    assert "human: Select Bus 'Munich'" in state["log"][-1]


def test_optimize_can_wait_for_the_end(server: Any, session: Any) -> None:
    run = ask(server, "optimize", wait=50)
    assert run["status"] == "solved"
    # The start is in the log, too.
    assert next(e.summary for e in session.log) == "Start the optimization"
    assert ask(server, "get_state")["results"]["outdated"] is False
    numbers = ask(server, "get_statistics")
    assert "color" not in json.dumps(numbers)
    wind = next(c for c in numbers["carriers"] if c["carrier"] == "wind")
    assert wind["curtailed"] == 3.4


def test_a_new_block_of_a_report_is_told_by_its_id(server: Any) -> None:
    text = "All about the price"
    report = ask(server, "edit_report", add=[{"kind": "text", "text": text}])
    [block] = report["blocks"]
    assert block["id"] and text not in json.dumps(report)
    [block] = ask(server, "get_report")["blocks"]
    assert block["text"] == text and "chart" not in block


def test_none_stays_where_it_says_something() -> None:
    """Null is left out of a schema only where it is what happens without it."""
    text, null = {"type": "string"}, {"type": "null"}
    assert shorten({"anyOf": [text, null], "default": None}) == text
    for says in ({}, {"default": "constraints"}):
        assert shorten({"anyOf": [text, null], **says}) == {
            "anyOf": [text, null],
            **says,
        }


def test_the_stages_that_the_agent_reads_can_be_sent_back(
    server: Any, session: Any, call: Any
) -> None:
    stage = {
        "name": "exact",
        "inputs": {
            "Generator": {
                "marginal_cost": {"Munich gas": 1234567.891},
                "carrier": {"Munich gas": "solar"},
            },
            "Carrier": {"color": {"gas": "#ff0000"}},
        },
        "overrides": [{"constraints": {"Line-fix-s-upper": None}}],
    }
    call("set_workflow", stages=[stage])
    before = json.dumps(session.notes)
    told = ask(server, "get_workflow")["stages"]
    call("set_workflow", stages=[{"name": "other"}])
    assert json.dumps(session.notes) != before
    ask(server, "set_workflow", stages=told)
    assert json.dumps(session.notes) == before


def test_a_price_says_where_it_is(server: Any, call: Any) -> None:
    call("optimize")
    call.wait_for_run()
    for where in ({}, {"components": [{"type": "Bus", "name": "Munich"}]}):
        place = call("explain_result", **where)["price"]["place"]
        assert ask(server, "explain_result", **where)["price"]["place"] == place


def test_an_answer_that_waits_ends_with_its_run(session: Any, call: Any) -> None:
    def run_until(end: Callable[[], Any]) -> Any:
        call("optimize")
        with ThreadPoolExecutor() as pool:
            answer = pool.submit(cast(Later, until_done(session, session.run, 50)).run)
            end()
            return answer.result(timeout=5)

    assert run_until(lambda: call("cancel_optimization")).status == "cancelled"
    call("duplicate_network")
    with pytest.raises(ActionError, match="was closed"):
        run_until(lambda: session.close_network(session.document))


def test_a_changed_report_says_what_is_old(server: Any, call: Any) -> None:
    demand = {"type": "Load", "attribute": "p_set", "change": "multiply"}
    call("run_sensitivity", **demand, values=[1, 1.1])
    call.wait_for_run()
    chart = {"kind": "chart", "chart": "runs", "metric": "total_cost"}
    call("edit_report", add=[chart])
    call("run_sensitivity", **demand, values=[1, 1.2])
    call.wait_for_run()
    [block] = ask(server, "edit_report", title="New")["blocks"]
    assert block["kept_chart"]["is_outdated"]


def test_a_capacity_that_the_agent_reads_can_be_fixed(server: Any, call: Any) -> None:
    call("new_network", hours=1)
    plant = {
        "bus": "b",
        "p_nom_extendable": True,
        "capital_cost": 7,
        "marginal_cost": 1,
    }
    call(
        "create_components",
        components=[
            {"type": "Bus", "name": "b"},
            {"type": "Load", "name": "l", "values": {"bus": "b", "p_set": 12345.6743}},
            {"type": "Generator", "name": "g", "values": plant},
        ],
    )
    call("optimize")
    call.wait_for_run()
    carriers = ask(server, "get_statistics")["carriers"]
    supply = next(each for each in carriers if each.get("capacity"))
    fixed = {"p_nom": supply["capacity"], "p_nom_extendable": False}
    changed = {"type": "Generator", "name": "g", "values": fixed}
    call("update_components", components=[changed])
    assert ask(server, "optimize", wait=50)["status"] == "solved"


def test_a_view_of_everything_says_so(server: Any, session: Any) -> None:
    session.view = {"optimization": {"part": "formulation", "kind": None}}
    assert '"kind": null' in json.dumps(ask(server, "get_state")["view"])
