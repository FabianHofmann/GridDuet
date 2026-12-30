"""The evaluation of the agent, with a script in place of the model."""

import argparse
import shlex
import sys
from pathlib import Path
from typing import Any

import pytest

from evals import run
from evals.requests import REQUESTS, Outcome, Request, says
from gridduet.core.parts import copy_network
from gridduet.core.session import Session

CITIES = [request for request in REQUESTS if request.network == "cities"]


@pytest.fixture
def options() -> argparse.Namespace:
    fake = Path(__file__).with_name("fake_claude.py")
    command = shlex.join([sys.executable, str(fake)])
    return run.parse(["--claude", command, "--timeout", "60"])


def test_it_plays_the_human_until_the_agent_is_done(
    options: argparse.Namespace, monkeypatch: Any
) -> None:
    monkeypatch.setattr(run.registry, "call", run.registry.call)
    run.record_calls()
    [wind] = run.chosen(["wind-in-bremen"])
    result = run.Trial(wind, options).run()
    # The script leaves out the second line. But its proposal was applied, and it
    # has gone on with the optimization.
    assert "no line to Hannover" in result.problems
    assert "it was not optimized" not in result.problems
    assert "optimize" in [call["tool"] for call in result.calls]
    assert ["agent", "Please apply it."] in result.transcript


def test_a_model_that_fails_is_told(options: argparse.Namespace) -> None:
    request = Request("crash", ("crash please",), lambda _: [])
    result = run.Trial(request, options).run()
    assert "out of memory" in result.problems[0]


@pytest.mark.parametrize("request_", CITIES, ids=lambda each: each.id)
def test_doing_nothing_is_never_right(request_: Request, session: Session) -> None:
    before = copy_network(session.network)
    outcome = Outcome(session, before, "", session.document.id)
    assert list(request_.check(outcome))


def test_numbers_in_an_answer() -> None:
    for text in (
        "It costs 3.72 million more",
        "3,717,424 more",
        "3.717.424 mehr",
        "Rund 3,72 Mio. mehr",
        "3 717 424",
        "from 2.77 to 6.48, so 3717 thousand",
    ):
        assert says(text, 3_717_424), text
    for text in ("", "It costs 2.77 million", "37 plants", "on 1 June 2030"):
        assert not says(text, 3_717_424), text
