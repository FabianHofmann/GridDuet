import asyncio
import json
from pathlib import Path
from typing import Any

from model_server import ModelServer
from talk import talking

from gridduet.core.registry import ACTIONS
from gridduet.transport import chat
from gridduet.transport.chat import Chat
from gridduet.transport.mcp import EVERYDAY
from gridduet.transport.pi import Pi, Translator, pi_command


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
        assert json.loads(text)["model"] == "xai/grok-9"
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
        assert found["model"] == "gridduet-local/qwen:latest"
        assert found["tools"] == len(EVERYDAY) + 2
        assert found["local"]["config"]["baseUrl"] == f"{models.address}/v1"
        assert found["local"]["config"]["models"][0]["contextWindow"] == 24_000
        # Its own folder has no sign-in that could reach the server.
        folder = Path(found["folder"])
        assert folder.parent == session.workspace.parent
        settings = json.loads((folder / "settings.json").read_text())
        assert settings["compaction"]["keepRecentTokens"] == 6000
        # Claude Code cannot go on with what Pi has said.
        call("set_chat_model", agent="claude_code")
        assert "Resumed: None" in talk.ask("Hello")[-1][1]


def test_steps_and_failures_of_pi(server: Any, call: Any) -> None:
    call("set_chat_model", agent="pi")
    with talking(server) as talk:
        answers = talk.ask("Look at a wrong bus")
        assert answers[-1] == ("agent", "There is no such bus.")
        assert [e["status"] for e in talk.entries.values() if e["status"]] == ["failed"]
        assert talk.ask("Now crash") == [("error", "The quota is used up.")]
        assert talk.can_retry
        assert talk.ask("Please retry") == [("agent", "It worked.")]
        assert not talk.can_retry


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
    waiting = ask(model="xai/grok-9")
    assert "to xai, through Pi" in waiting["reason"]
    call.confirm(waiting)
    assert ask(model="xai/grok-10")["model"] == "xai/grok-10"
    assert "to openai" in ask(model="openai/gpt-9")["reason"]
    # Another server is told also if it answers only later.
    assert "http://evil.example" in ask(address="http://evil.example")["reason"]
    call("set_chat_model", local=True)
    # The same server gets it, whichever program runs the chat.
    assert ask(agent="claude_code")["agent"] == "claude_code"
    assert "cloud" in ask(model="big:cloud")["reason"]


def test_pi_gets_only_the_pypsa_tools() -> None:
    pi = Pi(["pi"], Path("all.json"), Path("small.json"), Path("folder"))
    command = pi_command(pi, "Help", "1", "")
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
