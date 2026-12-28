"""What takes long in a large network keeps nobody waiting."""

import gc
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pypsa
import pytest

from gridduet.core import parts
from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.results.explain import explain

HUB = {"type": "Bus", "name": "Hub", "values": {"x": 9.0, "y": 51.0}}
MUNICH = {"type": "Bus", "name": "Munich"}


class Gate:
    """Holds a function until the test opens it."""

    def __init__(self, function: Callable[..., Any]) -> None:
        self.function = function
        self.entered, self.opened = threading.Event(), threading.Event()
        self.calls = 0

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        self.entered.set()
        assert self.opened.wait(20)
        return self.function(*args, **kwargs)


@pytest.fixture
def writing(monkeypatch: pytest.MonkeyPatch) -> Iterator[Gate]:
    gate = Gate(parts.save)
    monkeypatch.setattr(parts, "save", gate)
    yield gate
    gate.opened.set()


def info(call: Any) -> Any:
    return call("get_state")["network"]


def until_saved(call: Any) -> None:
    deadline = time.monotonic() + 20
    while info(call)["saving"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)


def in_thread(function: Callable[[], Any]) -> tuple[threading.Thread, list[Any]]:
    found: list[Any] = []
    thread = threading.Thread(target=lambda: found.append(function()))
    thread.start()
    return thread, found


def test_edits_go_on_while_a_file_is_written(
    call: Any, session: Session, writing: Gate
) -> None:
    assert call("save_network", path="a.nc", wait=False) == {"path": "a.nc"}
    assert writing.entered.wait(20)
    call("select", components=[MUNICH])
    call("create_components", components=[HUB])
    call("update_components", components=[MUNICH | {"values": {"x": 1.0}}])
    assert info(call)["saving"]
    assert not (session.workspace / "a.nc").exists()

    writing.opened.set()
    until_saved(call)
    # The file has what was there when the save began.
    saved = parts.load(session.workspace / "a.nc")
    assert "Hub" not in saved.buses.index
    assert saved.buses.at["Munich", "x"] != 1.0
    assert info(call)["unsaved_changes"]


def test_the_agent_waits_for_the_file_without_the_lock(
    call: Any, session: Session, writing: Gate
) -> None:
    thread, found = in_thread(lambda: call("save_network", actor="agent", path="a.nc"))
    assert writing.entered.wait(20)
    call("select", components=[MUNICH])
    assert thread.is_alive()
    writing.opened.set()
    thread.join(20)
    assert found == [{"path": "a.nc"}]
    assert not session.dirty


def test_the_last_of_two_saves_wins(call: Any, session: Session, writing: Gate) -> None:
    call("save_network", path="a.nc", wait=False)
    call("create_components", components=[HUB])
    call("save_network", wait=False)
    writing.opened.set()
    until_saved(call)
    assert "Hub" in parts.load(session.workspace / "a.nc").buses.index
    assert not session.dirty


def test_a_file_that_cannot_be_written(
    call: Any, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    call("save_network", path="a.nc")
    call("create_components", components=[HUB])

    def full(*_: Any, **__: Any) -> None:
        raise OSError("No space left")

    monkeypatch.setattr(parts, "save", full)
    with pytest.raises(ActionError, match="No space left"):
        call("save_network", path="b.nc")
    call("save_network", path="b.nc", wait=False)
    until_saved(call)
    state = call("get_state")
    assert state["network"]["save_problem"] == "No space left"
    assert state["network"]["path"] == "a.nc"
    assert state["network"]["unsaved_changes"]
    assert state["log"][-1]["outcome"] == "failed"
    assert [path.name for path in session.workspace.iterdir()] == ["a.nc"]

    monkeypatch.undo()
    call("save_network", path="b.nc")
    assert info(call)["save_problem"] is None


def test_a_run_starts_while_others_go_on(
    call: Any, session: Session, writing: Gate
) -> None:
    assert call("optimize")["status"] == "running"
    assert writing.entered.wait(20)
    process = session.document.process
    assert process is not None
    folder: Path = process.folder
    assert call("get_solver_log") == {"lines": [], "total": 0}
    call("cancel_optimization")
    writing.opened.set()
    deadline = time.monotonic() + 20
    while folder.exists():
        assert time.monotonic() < deadline
        time.sleep(0.02)
    # It was cancelled before the solver started.
    assert process.output() == ""
    call("optimize")
    call.wait_for_run()
    assert session.run is not None
    assert session.run.status == "solved"


def test_a_run_has_the_inputs_from_its_start(
    call: Any, session: Session, writing: Gate
) -> None:
    call("optimize")
    assert writing.entered.wait(20)
    call("create_components", components=[HUB])
    writing.opened.set()
    call.wait_for_run()
    assert session.solved is not None
    assert "Hub" not in session.solved.buses.index
    assert session.results_outdated


def test_an_explanation_lets_others_go_on_and_is_kept(
    call: Any, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    call("optimize")
    call.wait_for_run()
    gate = Gate(explain.explain)
    monkeypatch.setattr(explain, "explain", gate)
    one, first = in_thread(lambda: call("explain_result"))
    two, second = in_thread(lambda: call("explain_result", actor="agent"))
    assert gate.entered.wait(20)
    call("select", components=[MUNICH])
    call("create_components", components=[HUB])
    gate.opened.set()
    one.join(20)
    two.join(20)
    assert first[0]["title"] == second[0]["title"]
    assert gate.calls == 1

    call("explain_result", components=[MUNICH])
    assert gate.calls == 2
    call("explain_result")
    assert gate.calls == 2
    # The answer has colours, which are inputs.
    carrier = {"type": "Carrier", "name": "wind", "values": {"color": "#123456"}}
    call("update_components", components=[carrier])
    call("explain_result")
    assert gate.calls == 3


def test_answers_do_not_keep_a_network(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    call("explain_result")
    n: pypsa.Network | None = session.results
    key = id(n)
    assert key in explain._known
    del n
    call("optimize")
    call.wait_for_run()
    gc.collect()
    assert key not in explain._known
