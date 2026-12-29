import asyncio
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastmcp.exceptions import ToolError
from talk import talking

from gridduet.core.grid import ActionError
from gridduet.core.model import Choice, load
from gridduet.core.registry import ACTIONS
from gridduet.transport import chat
from gridduet.transport.local import local_command
from gridduet.transport.mcp import EVERYDAY, shorten


class ModelServer:
    """Lists models like Ollama."""

    def __init__(self) -> None:
        self.models = ["qwen:latest", "gemma"]
        self.context = 4096
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                name = {"name": outer.models[0], "context_length": outer.context}
                answers = {
                    "/v1/models": {"data": [{"id": each} for each in outer.models]},
                    "/api/ps": {"models": [name]},
                }
                body = json.dumps(answers[self.path]).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: Any) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def models() -> Iterator[ModelServer]:
    server = ModelServer()
    yield server
    server.http.shutdown()
    server.http.server_close()


def test_a_local_model_answers(
    server: Any, call: Any, session: Any, models: ModelServer, monkeypatch: Any
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    with talking(server) as talk:
        assert "Resumed: None" in talk.ask("Hello")[0][1]
        call("set_chat_model", local=True, address=f"{models.address}/v1/")
        talk.until(lambda talk: session.model.available and talk.readiness == "ready")
        assert call("get_state")["chat_model"] == {
            "local": True,
            "address": models.address,
            "model": "qwen:latest",
            "few_tools": True,
            "available": ["qwen:latest", "gemma"],
            "problem": None,
        }
        known = len(talk.entries)
        _, (_, text), small = talk.ask("What is the environment?")
        assert "does not know what was said" in talk.texts()[known][1]
        assert json.loads(text) == {
            "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1",
            "ANTHROPIC_API_KEY": "",
            "ANTHROPIC_BASE_URL": models.address,
            "ANTHROPIC_AUTH_TOKEN": "local",
            "model": "qwen:latest",
        }
        assert "only 4,096 tokens" in small[1]
        # It is told once, and the conversation goes on.
        [(_, text)] = talk.ask("Hello")
        assert "Resumed: None" not in text
        call("set_chat_model", local=False)
        assert "secret" in talk.ask("What is the environment?")[-1][1]


def test_the_steps_of_a_model_with_few_tools_have_names(
    server: Any, call: Any, session: Any, models: ModelServer
) -> None:
    models.context = 32_000
    call("set_chat_model", local=True, address=models.address, model="gemma")
    with talking(server) as talk:
        answers = talk.ask("Do something rare")
    assert [text for _, text in answers] == [
        "Find tools",
        "Show the table of lines",
        "There it is.",
    ]
    assert session.view_requests[-1]["action"] == "show_table"
    assert {e["status"] for e in talk.entries.values()} == {None, "done"}


def test_a_missing_model_is_told_and_found_later(
    server: Any, call: Any, session: Any, models: ModelServer, monkeypatch: Any
) -> None:
    monkeypatch.setattr(chat, "SECONDS_BETWEEN_CHECKS", 0.1)
    with talking(server) as talk:
        call("set_chat_model", local=True, address="http://127.0.0.1:9")
        talk.until(lambda talk: talk.readiness == "no model")
        assert "No model server answers" in session.model.problem
        [(kind, text)] = talk.ask("Hello")
        assert (kind, text) == ("error", session.model.problem)
        call("set_chat_model", address=models.address, model="new")
        talk.until(lambda talk: "no model 'new'" in (session.model.problem or ""))
        models.models.append("new")
        talk.until(lambda talk: talk.readiness == "ready")
        assert session.model.problem is None


def test_few_tools_reach_every_action(server: Any, session: Any) -> None:
    async def talk() -> None:
        async with server.agent(path="/mcp/small/") as agent:
            tools = {tool.name: tool for tool in await agent.list_tools()}
            assert set(tools) == {*EVERYDAY, "find_tools", "use_tool"}
            size = len(json.dumps([t.model_dump(mode="json") for t in tools.values()]))
            assert size < 32_000
            for name in ACTIONS:
                assert (
                    name in EVERYDAY or f"- {name}: " in tools["find_tools"].description
                )
            names = {"names": sorted(ACTIONS)}
            found = json.loads(
                (await agent.call_tool("find_tools", names)).content[0].text
            )
            assert [each["name"] for each in found] == sorted(ACTIONS)
            for each in found:
                schema = ACTIONS[each["name"]].parameters.model_json_schema()
                fields = each["arguments"].get("properties", {})
                assert fields.keys() == schema.get("properties", {}).keys()
            wanted = {"name": "set_preview", "arguments": {"on": False}}
            await agent.call_tool("use_tool", wanted)
            assert not session.preview
            wanted = {"name": "set_preveiw", "arguments": {"on": True}}
            with pytest.raises(ToolError, match="set_preview"):
                await agent.call_tool("use_tool", wanted)
            for arguments in ({"off": True}, "{", "[]"):
                wanted = {"name": "set_preview", "arguments": arguments}
                with pytest.raises(ToolError, match="find_tools"):
                    await agent.call_tool("use_tool", wanted)

    asyncio.run(talk())


def test_few_tools_do_not_go_around_a_confirmation(server: Any, call: Any) -> None:
    async def delete() -> Any:
        async with server.agent(path="/mcp/small/") as agent:
            loads = {"components": [{"type": "Load", "name": "Berlin load"}]}
            wanted = {"name": "delete_components", "arguments": loads}
            return await agent.call_tool("use_tool", wanted)

    answer = json.loads(asyncio.run(delete()).content[0].text)
    assert answer["status"] == "waiting_for_confirmation"
    assert "Berlin load" in call.names("Load")


def test_shorten_keeps_what_matters() -> None:
    schema = {
        "title": "Args",
        "additionalProperties": False,
        "properties": {
            "title": {"title": "Title", "type": "string", "default": ""},
            "one": {
                "anyOf": [{"type": "integer"}, {"type": "null"}],
                "default": None,
                "title": "One",
                "description": "A number",
            },
        },
        "required": ["title"],
    }
    assert shorten(schema) == {
        "properties": {
            "title": {"type": "string", "default": ""},
            "one": {"type": "integer", "description": "A number"},
        },
        "required": ["title"],
    }


def test_no_key_reaches_a_local_server() -> None:
    environment = {
        "PATH": "/bin",
        "NO_PROXY": "example.org",
        "ANTHROPIC_API_KEY": "secret",
        "ANTHROPIC_CUSTOM_HEADERS": "X-Key: secret",
        "CLAUDE_CODE_OAUTH_TOKEN": "secret",
        "CLAUDE_CODE_USE_BEDROCK": "1",
    }
    options, changed = local_command("http://localhost:1234", "qwen", environment)
    assert "secret" not in json.dumps([options, changed])
    assert changed["PATH"] == "/bin"
    assert changed["NO_PROXY"].startswith("example.org,localhost")
    assert changed["CLAUDE_CODE_USE_BEDROCK"] == ""
    _, changed = local_command("http://192.168.1.5:11434", "qwen", environment)
    assert changed["NO_PROXY"] == "example.org"


def test_the_human_confirms_another_server(call: Any, session: Any) -> None:
    waiting = call("set_chat_model", actor="agent", local=True)
    assert "http://localhost:11434" in waiting["reason"]
    assert not session.model.choice.local
    call.confirm(waiting)
    assert session.model.choice.local
    call("set_chat_model", actor="agent", model="qwen", few_tools=False)
    assert session.model.choice.model == "qwen"
    waiting = call("set_chat_model", actor="agent", address="http://evil.example")
    call.confirm(waiting, approve=False)
    assert session.model.choice.address == "http://localhost:11434"
    # Another server has other models.
    call("set_chat_model", address="http://192.168.1.5:11434")
    assert session.model.choice.model == ""


@pytest.mark.parametrize(
    "address", ["localhost:11434", "file:///etc/passwd", "http://", "http://a:b@c", ""]
)
def test_a_wrong_address_is_refused(call: Any, address: str) -> None:
    with pytest.raises(ActionError, match="not the address of a server"):
        call("set_chat_model", address=address)


def test_a_model_cannot_look_like_an_option(call: Any) -> None:
    with pytest.raises(ActionError):
        call("set_chat_model", model="--dangerously-skip-permissions")


def test_the_choice_outlives_the_app(tmp_path: Path, call: Any, session: Any) -> None:
    file = tmp_path / "config" / "model.json"
    session.model = load(file)
    call("set_chat_model", local=True, model="qwen")
    assert load(file).choice == Choice(local=True, model="qwen")
    for broken in ("{", "[]", '{"local": "yes"}', '{"other": 1}'):
        file.write_text(broken)
        assert load(file).choice == Choice()
