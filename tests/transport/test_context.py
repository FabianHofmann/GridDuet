"""How much the agent reads for each step, and how to make it less."""

import json
from typing import Any

import pytest
from model_server import ModelServer
from talk import talking

from gridduet.core import registry

SUMMARY = ("note", "The agent goes on with a summary of what was said.")


def test_the_chat_tells_its_tokens(server: Any, call: Any) -> None:
    with talking(server) as talk:
        assert talk.context is None
        assert call("get_state")["chat_context"] is None
        talk.ask("Hello")
        # What comes from the cache is read as well.
        expected = {"tokens": 40_000, "limit": 200_000, "shortened": False}
        assert talk.context == expected
        assert call("get_state")["chat_context"] == expected
        talk.ask("There is much to read")
        assert talk.context["tokens"] == 170_000
        call("clear_chat")
        talk.until(lambda talk: talk.conversation == 2)
        assert talk.context is None


def test_nothing_is_told_that_was_not_counted(server: Any) -> None:
    with talking(server) as talk:
        talk.ask("This is uncounted")
        assert talk.context["tokens"] is None
        assert not talk.context["shortened"]


def test_the_server_of_a_local_model_knows_its_limit(
    server: Any, call: Any, models: ModelServer
) -> None:
    with talking(server) as talk:
        talk.ask("Hello")
        call("set_chat_model", local=True, address=models.address)
        for agent in ("claude_code", "pi"):
            call("set_chat_model", agent=agent)
            for length in (24_000, 48_000):
                models.context = length
                talk.ask("Hello")
                assert talk.context["limit"] == length
        models.context = 0  # It does not say it, and the others only guess.
        talk.ask("Hello")
        assert talk.context == {"tokens": 7_500, "limit": None, "shortened": False}


def test_pi_tells_its_tokens(server: Any, call: Any) -> None:
    call("set_chat_model", agent="pi")
    with talking(server) as talk:
        talk.ask("Hello")
        expected = {"tokens": 7_500, "limit": 400_000, "shortened": False}
        assert talk.context == expected


@pytest.mark.parametrize("agent", ["claude_code", "pi"])
def test_shorten_the_conversation(
    server: Any, call: Any, agent: str, monkeypatch: Any
) -> None:
    call("set_chat_model", agent=agent)

    def shorten() -> tuple[str, str]:
        known = len(talk.entries)
        call("clear_chat", keep_summary=True)
        talk.until(lambda talk: len(talk.entries) > known and not talk.working)
        assert len(talk.entries) == known + 1
        assert not talk.can_retry
        return talk.texts()[-1]

    with talking(server) as talk:
        assert shorten() == ("note", "There is nothing to shorten yet.")
        before = talk.ask("Hello")[-1][1]
        assert shorten() == SUMMARY
        assert talk.context["tokens"] is None
        assert talk.context["shortened"]
        assert talk.conversation == 1
        answer = talk.ask("Hello")[-1][1]
        if agent == "pi":
            assert json.loads(answer)["session"] == json.loads(before)["session"]
        else:
            assert "Resumed: None" in before and "Resumed: None" not in answer
        assert talk.context["tokens"] and not talk.context["shortened"]

        for name in ("FAKE_CLAUDE_COMPACT_ERROR", "FAKE_PI_COMPACT_ERROR"):
            monkeypatch.setenv(name, "Not enough messages to compact.")
        before = talk.context
        assert shorten() == ("note", "The conversation is too short to sum it up.")
        for name in ("FAKE_CLAUDE_COMPACT_ERROR", "FAKE_PI_COMPACT_ERROR"):
            monkeypatch.setenv(name, "No room.")
        kind, text = shorten()
        assert kind == "error"
        assert text.endswith("No room.")
        assert talk.context == before


def test_the_agent_shortens_it_after_its_turn(server: Any) -> None:
    with talking(server) as talk:
        talk.tell(send="Please sum up")
        talk.until(lambda talk: SUMMARY in talk.texts() and not talk.working)
        assert talk.texts()[-3:] == [
            ("step", "Shorten the conversation"),
            ("agent", "I will."),
            SUMMARY,
        ]


def test_the_agent_asks_before_it_forgets(server: Any, session: Any) -> None:
    with talking(server) as talk:
        assert talk.ask("Please forget it")[-1] == ("agent", "I will.")
        assert talk.conversation == 1
        [waiting] = session.pending
        registry.resolve(session, waiting, True)
        talk.until(lambda talk: talk.conversation == 2)
        assert talk.texts() == []


def test_stop_also_stops_what_the_agent_wants_next(
    server: Any, session: Any, call: Any
) -> None:
    with talking(server) as talk:
        talk.tell(send="Do it slowly")
        talk.until(lambda talk: ("agent", "One moment.") in talk.texts())
        call("clear_chat", actor="agent", keep_summary=True)
        talk.tell(stop=True)
        talk.until(lambda talk: not talk.working)
        assert talk.texts()[-1] == ("note", "Stopped.")
        assert session.clearing is None


def test_a_failed_message_can_be_sent_again_after_shortening(
    server: Any, call: Any
) -> None:
    with talking(server) as talk:
        talk.ask("Hello")
        talk.ask("Now crash")
        assert talk.can_retry
        call("clear_chat", keep_summary=True)
        talk.until(lambda talk: SUMMARY in talk.texts() and not talk.working)
        assert talk.can_retry


def test_a_failure_does_not_blame_the_model(
    server: Any, call: Any, models: ModelServer
) -> None:
    models.context = 24_000
    call("set_chat_model", local=True, address=models.address)
    with talking(server) as talk:
        talk.ask("An uncounted crash")
        assert talk.context is None


def test_the_tokens_of_another_model_go_away(server: Any, call: Any) -> None:
    with talking(server) as talk:
        talk.ask("Hello")
        call("set_chat_model", agent="pi")
        talk.until(lambda talk: talk.context is None)
        assert call("get_state")["chat_context"] is None
