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


def say(text: str, then_calls: bool = False) -> None:
    part("text_start", contentIndex=0)
    for word in text.split(" "):
        part("text_delta", contentIndex=0, delta=word + " ")
    if then_calls:
        # As with most providers: the text ends only after the calls.
        part("toolcall_start", contentIndex=1)
        part("toolcall_end", contentIndex=1)
    part("text_end", contentIndex=0, content=text)
    end("toolUse" if then_calls else "stop")


def end(reason: str, problem: str | None = None) -> None:
    counted = {"input": 1_000, "cacheRead": 6_000, "cacheWrite": 500, "output": 9}
    message = {"role": "assistant", "stopReason": reason, "errorMessage": problem}
    emit("message_end", message=message | {"usage": counted})


async def main() -> None:
    setup = json.loads(os.environ["GRIDDUET_PI"])
    prompt = sys.stdin.read()
    if prompt == "/gridduet-shorten":
        emit("compaction_start", reason="manual")
        done = {"reason": "manual", "aborted": False, "willRetry": False}
        if problem := os.environ.get("FAKE_PI_COMPACT_ERROR"):
            emit("compaction_end", **done, errorMessage=f"Compaction failed: {problem}")
        else:
            emit("compaction_end", **done, result={"summary": "They said hello."})
        return
    entry = {"customType": "gridduet-window", "data": {"tokens": 400_000}}
    emit("entry_appended", entry=entry)
    emit("agent_start")
    async with Client(json.loads(Path(setup["mcp"]).read_text())) as tools:
        if "wrong" in prompt:
            say("I look.", then_calls=True)
            call = {"toolCallId": "call_1", "toolName": "mcp__pypsa__select"}
            arguments = {"components": [{"type": "Bus", "name": "Atlantis"}]}
            emit("tool_execution_start", **call, args=arguments)
            result = await tools.call_tool("select", arguments, raise_on_error=False)
            emit("tool_execution_end", **call, isError=result.is_error)
            say("There is no such bus.")
        elif "crash" in prompt:
            end("error", "The quota is used up.")
        elif "retry" in prompt:
            part("text_start", contentIndex=0)
            part("text_delta", contentIndex=0, delta="It wo")
            part("text_end", contentIndex=0, content="It wo")
            end("error", "Overloaded")
            emit("auto_retry_start")
            say("It worked.")
        elif "long" in prompt:
            part("text_start", contentIndex=0)
            part("text_delta", contentIndex=0, delta="Once upon a")
            part("text_end", contentIndex=0, content="Once upon a")
            end("length")
        else:
            found = {
                "session": OPTIONS.session_id,
                "model": OPTIONS.model,
                "provider": OPTIONS.provider,
                "tools": len(await tools.list_tools()),
                "local": setup.get("local"),
                "folder": OPTIONS.agent_dir,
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
parser.add_argument("--provider")
parser.add_argument("--agent-dir")
OPTIONS = parser.parse_known_args()[0]
asyncio.run(main())
