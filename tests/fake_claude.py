"""Plays Claude Code for the tests: the same options and output, but no model.

It really calls the PyPSA tools. What it does depends on words in the prompt.
"""

import argparse
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from fastmcp import Client

WIND = [
    {"type": "Bus", "name": "Bremen", "values": {"x": 8.8, "y": 53.08}},
    {"type": "Generator", "name": "Wind", "values": {"bus": "Bremen", "p_nom": 500}},
    {
        "type": "Line",
        "name": "Bremen-Hamburg",
        "values": {"bus0": "Bremen", "bus1": "Hamburg", "s_nom": 900, "x": 10},
    },
]


def emit(**event: Any) -> None:
    print(json.dumps(event | {"session_id": SESSION}), flush=True)


def say(text: str, **more: Any) -> None:
    if not more:
        emit(type="stream_event", event={"type": "content_block_start", "index": 0})
        for word in text.split(" "):
            delta = {"type": "text_delta", "text": word + " "}
            emit(
                type="stream_event",
                event={"type": "content_block_delta", "index": 0, "delta": delta},
            )
    content = [{"type": "text", "text": text}]
    emit(type="assistant", message={"content": content}, **more)


async def use(tools: Any, name: str, /, **arguments: Any) -> None:
    call = f"toolu_{uuid.uuid4().hex}"
    block = {"type": "tool_use", "id": call, "name": f"mcp__pypsa__{name}"}
    emit(type="assistant", message={"content": [block | {"input": arguments}]})
    result = await tools.call_tool(name, arguments, raise_on_error=False)
    answer = {"type": "tool_result", "tool_use_id": call, "is_error": result.is_error}
    emit(type="user", message={"content": [answer]})


def fail(text: str) -> None:
    emit(type="result", subtype="success", is_error=True, result=text)
    raise SystemExit(1)


def count(read: int, cached: int = 0) -> None:
    """As at the start of each message of the model."""
    usage = {"input_tokens": read, "cache_read_input_tokens": cached}
    message = {"model": MODEL, "usage": usage}
    emit(type="stream_event", event={"type": "message_start", "message": message})


def shorten() -> None:
    assert OPTIONS.resume
    if "--disable-slash-commands" in sys.argv:
        say("/compact isn't available in this environment.", model="<synthetic>")
        return
    emit(type="system", subtype="status", status="compacting")
    told: dict[str, Any] = {"type": "system", "subtype": "status", "status": None}
    if problem := os.environ.get("FAKE_CLAUDE_COMPACT_ERROR"):
        emit(**told, compact_result="failed", compact_error=problem)
        say(problem, model="<synthetic>")
        return
    emit(**told, compact_result="success")
    metadata = {"trigger": "manual", "pre_tokens": 1406, "post_tokens": 406}
    emit(type="system", subtype="compact_boundary", compact_metadata=metadata)
    emit(type="user", message={"content": "Summary: they said hello."})


async def answer(prompt: str, tools: Any) -> None:
    if prompt == "/compact":
        shorten()
        return
    if "uncounted" not in prompt:
        count(2_000, 38_000)
    if "Go on" in prompt:
        await use(tools, "optimize")
        await use(tools, "get_state", wait=50)
        await use(
            tools, "show_overview", components=[{"type": "Bus", "name": "Bremen"}]
        )
        say("Solved. The price is in the **Overview**.")
    elif "wind" in prompt:
        say("I add a wind farm.")
        await use(tools, "create_components", components=WIND)
        await use(tools, "propose_changes", title="Add wind", then="optimize")
        say("Please apply it.")
    elif "slowly" in prompt:
        say("One moment.")
        await asyncio.sleep(60)
    elif "sign in" in prompt:
        say("Please run /login", error="authentication_failed")
        fail("Please run /login")
    elif "crash" in prompt:
        print("out of memory", file=sys.stderr)
        raise SystemExit(3)
    elif "wrong" in prompt:
        await use(tools, "select", components=[{"type": "Bus", "name": "Atlantis"}])
        say("There is no such bus.")
    elif "environment" in prompt:
        names = ["CLAUDE_CODE_DISABLE_ATTACHMENTS", "ANTHROPIC_API_KEY"]
        names += ["ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN"]
        found = {name: os.environ.get(name) for name in names}
        say(json.dumps(found | {"model": OPTIONS.model}))
    elif "late" in prompt:
        # As with llama.cpp, the whole text comes after the start of the next block.
        # A blank text never comes as a whole.
        blank = {"type": "text_delta", "text": "\n\n"}
        text = {"type": "text_delta", "text": "I look."}
        for event in (
            {"type": "message_start"},
            {"type": "content_block_start", "index": 0},
            {"type": "content_block_delta", "index": 0, "delta": blank},
            {"type": "content_block_start", "index": 1},
            {"type": "content_block_delta", "index": 1, "delta": blank},
            {"type": "content_block_delta", "index": 1, "delta": text},
            {"type": "content_block_start", "index": 2},
        ):
            emit(type="stream_event", event=event)
        content = [{"type": "text", "text": "\n\nI look."}]
        emit(type="assistant", message={"content": content})
        await use(tools, "get_state")
        say("There it is.")
    elif "curtailment" in prompt:
        chosen = {"metric": "curtailment", "where": {"carrier": ["wind"]}}
        chosen["components"] = []
        charts = [{"chart": "map"}, {"chart": "time"}]
        steps = [{"action": "show_statistics", "arguments": chosen | c} for c in charts]
        await use(tools, "create_links", links=[[step] for step in steps])
        say("- [On the map](#view-1)\n- [Over time](#view-2)\n- [Gone](#view-9)")
    elif "much to read" in prompt:
        # Some servers only estimate at first.
        count(10)
        usage = {"input_tokens": 170_000, "output_tokens": 7}
        event = {"type": "message_delta", "delta": {}, "usage": usage}
        emit(type="stream_event", event=event)
        say("I have read it.")
    elif "forget" in prompt or "sum up" in prompt:
        await use(tools, "clear_chat", keep_summary="sum up" in prompt)
        say("I will.")
    elif "rare" in prompt:
        await use(tools, "find_tools", names=["show_table"])
        wanted = {"name": "show_table", "arguments": '{"type": "Line"}'}
        await use(tools, "use_tool", **wanted)
        say("There it is.")
    else:
        say(f"Resumed: {OPTIONS.resume}. Prompt: {prompt}")


async def main() -> None:
    config = json.loads(Path(OPTIONS.mcp_config).read_text())
    emit(type="system", subtype="init")
    try:
        async with Client(config) as tools:
            await answer(sys.stdin.read(), tools)
    except asyncio.CancelledError:
        emit(type="result", subtype="error_during_execution", is_error=True)
        raise SystemExit(1) from None
    models = {MODEL: {"contextWindow": 200_000}, "small": {"contextWindow": 9}}
    emit(type="result", subtype="success", is_error=False, result="", modelUsage=models)


MODEL = "claude-fake"
if sys.argv[1:] == ["auth", "status"]:
    # A file that says if someone is signed in. Without it, someone is.
    status = os.environ.get("FAKE_CLAUDE_STATUS")
    print("Welcome to this computer!")
    print(Path(status).read_text() if status else '{"loggedIn": true}')
    raise SystemExit

parser = argparse.ArgumentParser(allow_abbrev=False)
parser.add_argument("--mcp-config", required=True)
parser.add_argument("--resume")
parser.add_argument("--model")
OPTIONS = parser.parse_known_args()[0]
SESSION = OPTIONS.resume or str(uuid.uuid4())
print("Welcome to this computer!")  # A login shell may do this.
asyncio.run(main())
