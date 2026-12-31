"""What the agent reads: short, but without losing what matters."""

import asyncio
import json
from typing import Any

from gridduet.core.registry import ACTIONS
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
