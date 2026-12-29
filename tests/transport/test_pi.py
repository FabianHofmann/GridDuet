import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from model_server import ModelServer
from talk import talking

from gridduet.core.grid import ActionError
from gridduet.core.registry import ACTIONS
from gridduet.transport import chat
from gridduet.transport.chat import Chat
from gridduet.transport.local import PLENTY, read_context
from gridduet.transport.mcp import EVERYDAY
from gridduet.transport.pi import (
    Pi,
    Translator,
    pi_command,
    pi_environment,
    read_models,
)


def test_pi_answers_with_its_providers(server: Any, call: Any, session: Any) -> None:
    call("select", components=[{"type": "Bus", "name": "Berlin"}])
    with talking(server) as talk:
        call("set_chat_model", agent="pi")
        talk.until(lambda talk: talk.models and talk.readiness == "ready")
        assert talk.models == ["openai/gpt-9", "xai/grok-9"]
        # The list can be long, and the agent reads the state again and again.
        assert "available" not in call("get_state")["chat_model"]
        assert call("set_chat_model")["available"] == talk.models
        [(kind, text)] = talk.ask("Hello")
        first = json.loads(text)
        assert kind == "agent"
        assert first["model"] is first["local"] is first["folder"] is None
        assert first["tools"] == len(ACTIONS)
        assert first["selected"]
        [(_, text)] = talk.ask("And now?")
        assert json.loads(text)["session"] == first["session"]
        call("set_chat_model", model="xai/grok-9")
        text = talk.ask("Hello")[-1][1]
        assert json.loads(text)["model"] == "grok-9"
        assert json.loads(text)["provider"] == "xai"
        assert json.loads(text)["session"] != first["session"]
        assert "xai/grok-9 answers from here on" in str(talk.texts())


def test_pi_uses_a_local_model(
    server: Any, call: Any, session: Any, models: ModelServer
) -> None:
    models.context = 24_000
    call("set_chat_model", agent="pi", local=True, address=models.address)
    with talking(server) as talk:
        [(_, text)] = talk.ask("Hello")
        found = json.loads(text)
        assert found["model"] == "qwen:latest"
        assert found["tools"] == len(EVERYDAY) + 2
        assert found["local"]["config"]["baseUrl"] == f"{models.address}/v1"
        assert found["local"]["config"]["models"][0]["contextWindow"] == 24_000
        # Its own folder has no sign-in that could reach the server.
        folder = Path(found["folder"])
        assert folder.parent == session.workspace.parent
        settings = json.loads((folder / "settings.json").read_text())
        assert settings["compaction"]["keepRecentTokens"] == 3000
        # Claude Code cannot go on with what Pi has said.
        call("set_chat_model", agent="claude_code")
        assert "Resumed: None" in talk.ask("Hello")[-1][1]


def test_steps_and_failures_of_pi(server: Any, call: Any) -> None:
    call("set_chat_model", agent="pi")
    with talking(server) as talk:
        answers = talk.ask("Look at a wrong bus")
        texts = [text for kind, text in answers if kind == "agent"]
        assert texts == ["I look.", "There is no such bus."]
        assert [e["status"] for e in talk.entries.values() if e["status"]] == ["failed"]
        assert talk.ask("Now crash") == [("error", "The quota is used up.")]
        known = len(talk.entries)
        talk.tell(retry=True)
        talk.until(lambda talk: len(talk.entries) > known and not talk.working)
        assert talk.texts()[-1] == ("error", "The quota is used up.")
        assert talk.can_retry
        answers = talk.ask("Please retry")
        assert answers == [("agent", "It wo …"), ("agent", "It worked.")]
        assert not talk.can_retry
        answers = talk.ask("Tell a long story")
        assert answers[0] == ("agent", "Once upon a …")
        assert "cut off" in answers[1][1]


def test_the_chat_says_if_pi_is_not_signed_in(
    server: Any, call: Any, monkeypatch: Any, tmp_path: Path
) -> None:
    table = tmp_path / "models"
    table.write_text("No models available. Use /login to log into a provider.")
    monkeypatch.setenv("FAKE_PI_MODELS", str(table))
    monkeypatch.setattr(chat, "SECONDS_BETWEEN_CHECKS", 0.1)
    call("set_chat_model", agent="pi")
    with talking(server) as talk:
        talk.until(lambda talk: talk.readiness == "signed out")
        table.write_text("provider model context\nopenai gpt-9 400K\n")
        talk.until(lambda talk: talk.readiness == "ready")
        assert talk.models == ["openai/gpt-9"]


def test_pi_may_be_missing(session: Any, call: Any, monkeypatch: Any) -> None:
    monkeypatch.delenv("SHELL", raising=False)
    call("set_chat_model", agent="pi")

    async def ask(pi: Pi | None) -> str:
        chat = Chat(session, ["cat"], pi=pi)
        chat.send("Hello")
        assert chat.task is not None
        await chat.task
        return chat.entries[-1]["text"]

    missing = Pi(["there-is-no-such-program"], Path(), Path(), Path())
    for pi in (None, missing):
        assert "Pi is not installed" in asyncio.run(ask(pi))


def test_the_human_confirms_who_gets_the_chat(call: Any, session: Any) -> None:
    def ask(**arguments: Any) -> Any:
        return call("set_chat_model", actor="agent", **arguments)

    waiting = ask(agent="pi")
    assert "the provider that you use in Pi" in waiting["reason"]
    call.confirm(waiting)
    table = "provider model context\nxai grok-9 1M\nxai grok-10 1M\nopenai gpt-9 1M"
    session.model.providers = read_models(f"{table}\nopenai/eu gpt-9 1M")
    # Pi would look for these at another provider, and the human would read a lie.
    for name in ("openai/gpt-oss", "your own computer/gpt-9", "grok-9"):
        with pytest.raises(ActionError, match="has not listed"):
            ask(model=name)
    waiting = ask(model="xai/grok-9")
    assert "to xai, through Pi" in waiting["reason"]
    call.confirm(waiting)
    assert ask(model="xai/grok-10")["model"] == "xai/grok-10"
    assert "to openai, through" in ask(model="openai/gpt-9")["reason"]
    waiting = ask(model="openai/eu/gpt-9")
    assert "to openai/eu, through" in waiting["reason"]
    call.confirm(waiting)
    choice = session.model.choice
    pi = Pi(["pi"], Path(), Path(), Path())
    command = pi_command(pi, "Help", "1", choice.pi_provider, choice.pi_model)
    assert command[-4:] == ["--provider", "openai/eu", "--model", "gpt-9"]
    # Another server is told also if it answers only later.
    assert "http://evil.example" in ask(address="http://evil.example")["reason"]
    call("set_chat_model", local=True)
    # The same server gets it, whichever program runs the chat.
    assert ask(agent="claude_code")["agent"] == "claude_code"
    assert "cloud" in ask(model="big:cloud")["reason"]


def test_pi_gets_only_the_pypsa_tools() -> None:
    pi = Pi(["pi"], Path("all.json"), Path("small.json"), Path("folder"))
    command = pi_command(pi, "Help", "1")
    needed = {"--no-builtin-tools", "--no-extensions", "mcp__pypsa__*"}
    needed |= {"--no-context-files", "--no-approve", "--no-skills"}
    assert needed <= set(command)
    assert not any(each == "--model" for each in command)


def test_a_failure_that_pi_overcomes_is_none() -> None:
    translator = Translator("1")
    failed = {"role": "assistant", "stopReason": "error", "errorMessage": "Overloaded"}
    fine = {"role": "assistant", "stopReason": "stop"}
    events = [
        event
        for message in (failed, fine)
        for event in translator.read({"type": "message_end", "message": message})
    ]
    assert events == []
    [result] = translator.read({"type": "agent_settled"})
    assert not result["is_error"]


def test_all_tools_leave_room_for_an_answer(
    server: Any, call: Any, models: ModelServer
) -> None:
    call("set_chat_model", agent="pi", local=True, address=models.address)
    call("set_chat_model", few_tools=False)
    with talking(server) as talk:
        (_, text), (kind, note) = talk.ask("Hello")
        config = json.loads(text)["local"]["config"]
        assert config["models"][0]["contextWindow"] == PLENTY
        assert kind == "note"
        assert "only 4,096 tokens" in note


@pytest.mark.parametrize(
    ("path", "answer"),
    [
        ("/api/ps", {"models": [{"name": "qwen:latest", "context_length": 9000}]}),
        ("/api/v0/models", {"data": [{"id": "qwen", "loaded_context_length": 9000}]}),
        ("/props", {"default_generation_settings": {"n_ctx": 9000}}),
    ],
)
def test_servers_say_how_much_a_model_reads(
    monkeypatch: Any, path: str, answer: Any
) -> None:
    async def ask(_: str, asked: str) -> Any:
        return answer if asked == path else {"error": "unknown"}

    monkeypatch.setattr("gridduet.transport.local.ask", ask)
    assert asyncio.run(read_context("http://a", "qwen")) == 9000
    answer = {"default_generation_settings": {"n_ctx": 0}}  # Without a model yet.
    assert asyncio.run(read_context("http://a", "qwen")) is None or path != "/props"
    assert path == "/props" or asyncio.run(read_context("http://a", "gemma")) is None


def test_pi_reaches_gridduet_without_a_proxy() -> None:
    pi = Pi(["pi"], Path("all.json"), Path("small.json"), Path("folder"))
    environment = pi_environment(pi, False, {"HTTP_PROXY": "http://proxy"})
    assert "127.0.0.1" in environment["NO_PROXY"]
    assert "127.0.0.1" in environment["no_proxy"]
