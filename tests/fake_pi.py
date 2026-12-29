"""Plays Pi for the tests: the same options and events, but no model."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from fastmcp import Client


def emit(type_: str, **event: Any) -> None:
    print(json.dumps({"type": type_, **event}), flush=True)


def part(type_: str, **more: Any) -> None:
    emit("message_update", assistantMessageEvent={"type": type_, **more})


def say(text: str) -> None:
    part("text_start")
    for word in text.split(" "):
        part("text_delta", delta=word + " ")
    part("text_end", content=text)
    end("stop")


def end(reason: str, problem: str | None = None) -> None:
    message = {"role": "assistant", "stopReason": reason, "errorMessage": problem}
    emit("message_end", message=message)


async def main() -> None:
    setup = json.loads(os.environ["GRIDDUET_PI"])
    prompt = sys.stdin.read()
    emit("agent_start")
    async with Client(json.loads(Path(setup["mcp"]).read_text())) as tools:
        if "wrong" in prompt:
            call = {"toolCallId": "call_1", "toolName": "mcp__pypsa__select"}
            arguments = {"components": [{"type": "Bus", "name": "Atlantis"}]}
            emit("tool_execution_start", **call, args=arguments)
            result = await tools.call_tool("select", arguments, raise_on_error=False)
            emit("tool_execution_end", **call, isError=result.is_error)
            say("There is no such bus.")
        elif "crash" in prompt:
            end("error", "The quota is used up.")
        elif "retry" in prompt:
            end("error", "Overloaded")
            emit("auto_retry_start")
            say("It worked.")
        else:
            found = {
                "session": OPTIONS.session_id,
                "model": OPTIONS.model,
                "tools": len(await tools.list_tools()),
                "local": setup.get("local"),
                "folder": os.environ.get("PI_CODING_AGENT_DIR"),
                "selected": "Berlin" in prompt,
            }
            say(json.dumps(found))
    emit("agent_settled")


print("Welcome to this computer!")  # A login shell may do this.
if "--list-models" in sys.argv:
    # A file that says who is signed in. Without it, someone is.
    found = os.environ.get("FAKE_PI_MODELS")
    table = "provider  model    context\nopenai    gpt-9    400K\nxai       grok-9   1M"
    print(Path(found).read_text() if found else table)
    raise SystemExit
parser = argparse.ArgumentParser(allow_abbrev=False)
parser.add_argument("--session-id", required=True)
parser.add_argument("--model")
OPTIONS = parser.parse_known_args()[0]
asyncio.run(main())
