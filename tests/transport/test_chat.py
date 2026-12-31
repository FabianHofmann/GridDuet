import asyncio
import json
import time
from typing import Any

from talk import talking

from gridduet.core import registry
from gridduet.transport import chat
from gridduet.transport.chat import Chat, chat_command


def test_a_conversation_goes_on(server: Any, call: Any) -> None:
    call("select", components=[{"type": "Bus", "name": "Berlin"}])
    with talking(server) as talk:
        [(kind, first)] = talk.ask("Hello")
        [(_, second)] = talk.ask("And now?")
    assert kind == "agent"
    assert "Resumed: None" in first
    assert "Berlin" in first
    assert "Resumed: None" not in second
    with talking(server) as talk:  # As after a reload of the page.
        assert len(talk.entries) == 4


def test_the_agent_goes_on_after_its_changes_are_applied(
    server: Any, session: Any, call: Any
) -> None:
    session.preview = True
    with talking(server) as talk:
        answers = talk.ask("Add wind in Bremen")
        assert answers == [
            ("agent", "I add a wind farm."),
            (
                "step",
                "Create Bus 'Bremen', Generator 'Wind', Line 'Bremen-Hamburg'",
            ),
            ("step", "Propose: Add wind"),
            ("agent", "Please apply it."),
        ]
        assert "Bremen" not in session.network.buses.index
        call("apply_proposal", version=session.proposal.state_id)
        talk.until(lambda talk: "Solved" in talk.texts()[-1][1] and not talk.working)
    assert ("note", "You applied the changes. Next: optimize") in talk.texts()
    assert session.run.status == "solved"
    assert session.selection == [{"type": "Bus", "name": "Bremen"}]
    assert {e["status"] for e in talk.entries.values()} == {None, "done"}


def test_the_agent_hears_of_discarded_changes(
    server: Any, session: Any, call: Any
) -> None:
    session.preview = True
    with talking(server) as talk:
        talk.ask("Add wind in Bremen")
        call("discard_proposal")
        talk.until(lambda talk: talk.texts()[-1][0] == "note")
        assert "You discarded the changes" in talk.texts()[-1][1]
        [(_, text)] = talk.ask("Hello")
        assert "discarded the changes" in text
        [(_, text)] = talk.ask("Hello")
        assert "discarded" not in text


def test_the_agent_knows_what_it_has_discarded(
    server: Any, session: Any, call: Any
) -> None:
    session.preview = True
    with talking(server) as talk:
        talk.ask("Add wind in Bremen")
        call("discard_proposal", actor="agent")
        [(_, text)] = talk.ask("Hello")
        assert "discarded" not in text


def test_stop_and_start_again(server: Any, call: Any) -> None:
    with talking(server) as talk:
        talk.tell(send="Do it slowly")
        talk.until(lambda talk: ("agent", "One moment.") in talk.texts())
        talk.tell(send="Not while it works")
        started = time.monotonic()
        talk.tell(stop=True)
        talk.until(lambda talk: not talk.working)
        assert time.monotonic() - started < 4
        assert [kind for kind, _ in talk.texts()] == ["human", "agent", "note"]
        call("clear_chat")
        talk.until(lambda talk: talk.conversation == 2)
        assert talk.texts() == []
        [(_, text)] = talk.ask("Hello")
        assert "Resumed: None" in text


def test_a_message_can_be_cancelled_at_once(session: Any) -> None:
    async def restart() -> bool:
        chat = Chat(session, ["cat"])
        chat.send("Hello")
        await chat.restart()
        return chat.working

    assert not asyncio.run(restart())


def test_the_agent_hears_what_was_left_out(
    server: Any, session: Any, call: Any
) -> None:
    session.preview = True
    with talking(server) as talk:
        talk.ask("Add wind in Bremen")
        session.proposal.then = None
        step = {"type": "Line", "name": "Hamburg-Berlin", "values": {"s_nom": 1}}
        call("update_components", actor="agent", components=[step])
        call.confirm(call("delete_components", components=[step_ref(step)]))
        call("apply_proposal", version=session.proposal.state_id)
        talk.until(
            lambda talk: talk.texts()[-1] == ("note", "You applied the changes.")
        )
        [(_, text)] = talk.ask("Hello")
    assert "left out" in text
    assert "Hamburg-Berlin" in text


def step_ref(step: dict[str, Any]) -> dict[str, Any]:
    return {"type": step["type"], "name": step["name"]}


def test_a_prompt_cannot_read_files(server: Any) -> None:
    with talking(server) as talk:
        [(_, text)] = talk.ask("What is the environment?")
    assert json.loads(text)["CLAUDE_CODE_DISABLE_ATTACHMENTS"] == "1"


def test_problems_are_told(server: Any) -> None:
    with talking(server) as talk:
        [(kind, text)] = talk.ask("I did not sign in")
        assert (kind, text) == ("error", "Claude Code is not signed in.")
        assert talk.entries[2]["needs_sign_in"]
        [(kind, text)] = talk.ask("Now crash")
        assert kind == "error"
        assert "out of memory" in text
        talk.ask("Look at a wrong bus")
        assert [e["status"] for e in talk.entries.values() if e["status"]] == ["failed"]


def test_a_failed_turn_can_start_again(server: Any, call: Any) -> None:
    with talking(server) as talk:
        assert not talk.can_retry
        talk.ask("Now crash")
        talk.until(lambda talk: talk.can_retry)
        known = len(talk.entries)
        talk.tell(retry=True)
        talk.until(lambda talk: len(talk.entries) > known and not talk.working)
        # The same message, which is not shown twice.
        assert [kind for kind, _ in talk.texts()] == ["human", "error", "error"]
        talk.ask("Hello")
        assert not talk.can_retry


def test_the_chat_says_early_if_nobody_is_signed_in(
    server: Any, monkeypatch: Any, tmp_path: Any
) -> None:
    status = tmp_path / "status.json"
    status.write_text('{"loggedIn": false}')
    monkeypatch.setenv("FAKE_CLAUDE_STATUS", str(status))
    monkeypatch.setattr(chat, "SECONDS_BETWEEN_CHECKS", 0.1)
    with talking(server) as talk:
        talk.until(lambda talk: talk.readiness == "signed out")
        status.write_text('{"loggedIn": true}')
        talk.until(lambda talk: talk.readiness == "ready")


def test_claude_code_may_be_missing(session: Any, monkeypatch: Any) -> None:
    monkeypatch.delenv("SHELL", raising=False)

    async def ask() -> str:
        chat = Chat(session, ["there-is-no-such-program"])
        chat.send("Hello")
        assert chat.task is not None
        await chat.task
        return chat.entries[-1]["text"]

    assert "not installed" in asyncio.run(ask())


def test_the_chat_gets_only_the_pypsa_tools() -> None:
    command = chat_command(["claude"], "/tmp/mcp.json")
    # ToolSearch only loads PyPSA tools: Claude Code gets no files and no shell.
    assert {
        "--tools=ToolSearch",
        "--strict-mcp-config",
        "--setting-sources=user",
    } <= set(command)
    assert {"propose_changes", "open_panel"} <= set(registry.ACTIONS)
