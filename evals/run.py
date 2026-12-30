"""Send the requests to the real agent, as the page does, and look at what happened.

    uv run python -m evals.run                                   # Claude
    uv run python -m evals.run --local http://localhost:11434    # a local model
    uv run python -m evals.run double-solar question             # only some

Each request gets an app of its own. This plays the human as well, who applies each
proposal and confirms each question of the app.
"""

import argparse
import contextlib
import json
import logging
import shlex
import signal
import socket
import sys
import tempfile
import threading
import time
import traceback
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import uvicorn
from websockets.sync.client import connect

from evals.requests import REQUESTS, Outcome, Request
from gridduet.cli import HOST, listen, mcp_config
from gridduet.core import registry
from gridduet.core.grid import Json
from gridduet.core.model import ChatModel
from gridduet.core.parts import copy_network
from gridduet.core.session import Session
from gridduet.features import load_features
from gridduet.transport.chat import chat_command
from gridduet.transport.pi import Pi
from gridduet.transport.security import Access
from gridduet.transport.server import build_app

PRESET = "pypsa_eur_electricity"
MOST_ANSWERS = 8
"""A model that proposes again and again would never end."""
SECONDS_TO_GO_ON = 1
"""After the human has applied something, the agent needs a moment to start again."""


@dataclass
class Result:
    id: str
    problems: list[str]
    seconds: float
    calls: list[Json]
    """The tools that the agent has used, with their arguments and errors."""
    transcript: list[list[str]]

    @property
    def refused(self) -> int:
        return sum(1 for call in self.calls if call["error"])


@dataclass
class Trial:
    """One request in an app of its own."""

    request: Request
    options: argparse.Namespace
    calls: list[Json] = field(default_factory=list)
    entries: dict[int, Json] = field(default_factory=dict)
    working: bool = False

    def run(self) -> Result:
        start = time.monotonic()
        problems: list[str] = []
        if STOPPED.is_set():
            return Result(self.request.id, ["stopped"], 0, [], [])
        try:
            with tempfile.TemporaryDirectory(prefix="gridduet-eval-") as folder:
                problems = self._try(Path(folder), start + self.options.timeout)
        except TimeoutError as error:
            problems = [str(error)]
        except Exception as error:
            traceback.print_exc()
            problems = [f"the check failed: {type(error).__name__}: {error}"]
        transcript = [[e["kind"], e["text"]] for e in self.entries.values()]
        seconds = round(time.monotonic() - start, 1)
        return Result(self.request.id, problems, seconds, self.calls, transcript)

    def _try(self, folder: Path, deadline: float) -> list[str]:
        workspace = folder / "workspace"
        workspace.mkdir()
        session = Session(workspace, preview=True)
        session.model = choose_model(self.options)
        if self.request.network == "europe":
            open_preset(session, deadline)
        before, first = copy_network(session.network), session.document.id
        RECORDS[id(session)] = self.calls
        with (
            serving(session, folder, self.options) as (url, access),
            connect(
                f"{url.replace('http', 'ws')}/ws/chat",
                origin=url,  # type: ignore[arg-type]
                subprotocols=["gridduet", access.human_token],  # type: ignore[list-item]
            ) as page,
        ):
            for message in self.request.say:
                known = len(self.entries)
                page.send(json.dumps({"send": message}))
                while len(self.entries) == known:
                    check_time(deadline, "the chat does not answer")
                    self._update(page, 1)
                self._read(page, deadline)
                self._answer_as_human(page, session, deadline)
            said = [e["text"] for e in self.entries.values() if e["kind"] == "agent"]
            errors = [e["text"] for e in self.entries.values() if e["kind"] == "error"]
            outcome = Outcome(session, before, "\n".join(said), first)
            return errors + list(self.request.check(outcome))

    def _read(self, page: Any, deadline: float) -> None:
        """Follow the chat until the agent has ended its turn."""
        while self.working:
            if STOPPED.is_set():
                raise TimeoutError("stopped")
            left = deadline - time.monotonic()
            if left <= 0:
                page.send(json.dumps({"stop": True}))
                raise TimeoutError(f"no end after {self.options.timeout} seconds")
            self._update(page, min(left, 1))

    def _update(self, page: Any, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            update = json.loads(page.recv(seconds))
            self.working = update["working"]
            self.entries |= {entry["id"]: entry for entry in update["entries"]}

    def _answer_as_human(self, page: Any, session: Session, deadline: float) -> None:
        for _ in range(MOST_ANSWERS):
            if not decide(session):
                wait_for_runs(session, deadline)
                return
            self._update(page, SECONDS_TO_GO_ON)
            until = time.monotonic() + SECONDS_TO_GO_ON
            while not self.working and time.monotonic() < until:
                self._update(page, SECONDS_TO_GO_ON / 4)
            self._read(page, deadline)
        raise TimeoutError(f"the agent asked more than {MOST_ANSWERS} times")


def check_time(deadline: float, late: str) -> None:
    if STOPPED.is_set():
        raise TimeoutError("stopped")
    if time.monotonic() > deadline:
        raise TimeoutError(late)


RECORDS: dict[int, list[Json]] = {}
STOPPED = threading.Event()
"""Else the agents would go on without this, and use a plan or a local server."""


def record_calls() -> None:
    """Keep what the agent asks for, because the chat shows only names."""
    call = registry.call

    def recorded(session: Session, name: str, arguments: Json, actor: Any) -> Any:
        entry = {"tool": name, "arguments": arguments, "error": None}
        if actor == "agent" and id(session) in RECORDS:
            RECORDS[id(session)].append(entry)
        try:
            return call(session, name, arguments, actor)
        except Exception as error:
            entry["error"] = str(error)
            raise

    registry.call = recorded


def choose_model(options: argparse.Namespace) -> ChatModel:
    model = ChatModel()
    if options.local:
        registry.call(
            chooser := Session(Path.cwd(), model=model),
            "set_chat_model",
            {
                "agent": "pi" if options.with_pi else "claude_code",
                "local": True,
                "address": options.local,
                "model": options.model,
                "few_tools": not options.all_tools,
            },
            "human",
        )
        return chooser.model
    return model


def open_preset(session: Session, deadline: float) -> None:
    registry.call(session, "open_preset", {"preset": PRESET}, "human")
    while session.downloads:
        problem = session.downloads.get(PRESET, {}).get("problem")
        if problem:
            raise TimeoutError(f"cannot open the network: {problem}")
        check_time(deadline, "the network did not open in time")
        time.sleep(0.1)


def decide(session: Session) -> bool:
    """Apply what is proposed and confirm what the app asks. False if nothing waits."""
    for id_ in list(session.pending):
        with contextlib.suppress(registry.ActionError):
            registry.resolve(session, id_, True)
            return True
    for document in session.documents:
        if document.proposal is None:
            continue
        with session.lock, session.at(document.id):
            version = document.proposal.state_id
            if not document.proposal.changes and not document.proposal.parts:
                registry.call(session, "discard_proposal", {}, "human")
            else:
                registry.call(session, "apply_proposal", {"version": version}, "human")
        return True
    return False


def wait_for_runs(session: Session, deadline: float) -> None:
    def is_running() -> bool:
        runs = [d.run for d in session.documents if d.run is not None]
        return any(run.status in {"queued", "running"} for run in runs)

    while is_running() or any(d.saving for d in session.documents):
        check_time(deadline, "the optimization did not end")
        time.sleep(0.1)


@contextlib.contextmanager
def serving(
    session: Session, folder: Path, options: argparse.Namespace
) -> Iterator[tuple[str, Access]]:
    listener: socket.socket = listen(0)
    access = Access(listener.getsockname()[1])
    config, small_config = folder / "mcp.json", folder / "small-mcp.json"
    config.write_text(mcp_config(access))
    small_config.write_text(mcp_config(access, "/mcp/small/"))
    claude = shlex.split(options.claude)
    app = build_app(
        session,
        access,
        ["sh"],
        chat_command(claude, str(config)),
        chat_command(claude, str(small_config), small=True),
        Pi(shlex.split(options.pi), config, small_config, folder / "pi"),
    )
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=3)
    )
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [listener]}, daemon=True
    )
    thread.start()
    try:
        while not server.started:
            if not thread.is_alive():
                raise RuntimeError("the server did not start")
            time.sleep(0.02)
        yield f"http://{HOST}:{access.port}", access
    finally:
        server.should_exit = True
        thread.join(10)


def chosen(words: list[str]) -> list[Request]:
    """By their id or tag. All without a word."""
    known = {r.id for r in REQUESTS} | {tag for r in REQUESTS for tag in r.tags}
    unknown = set(words) - known
    if unknown:
        raise SystemExit(f"Unknown: {', '.join(unknown)}. There are {sorted(known)}.")
    wanted = set(words) or known
    return [r for r in REQUESTS if r.id in wanted or wanted & set(r.tags)]


def tell(result: Result) -> None:
    mark = "FAILED" if result.problems else "ok"
    print(
        f"{mark:7}{result.id:20}{result.seconds:7.0f} s"
        f"{len(result.calls):4} calls, {result.refused} refused",
        flush=True,
    )
    for problem in result.problems:
        print(f"         {problem}", flush=True)


def compare(results: list[Result], file: Path) -> None:
    """How each request did before, with the same or with another model."""
    before: dict[str, list[bool]] = {}
    for old in json.loads(file.read_text())["results"]:
        before.setdefault(old["id"], []).append(not old["problems"])
    now: dict[str, list[bool]] = {}
    for result in results:
        now.setdefault(result.id, []).append(not result.problems)
    print(f"\nCompared with {file}:")
    for id_, passed in now.items():
        old = before.get(id_)
        was = f"{sum(old)} of {len(old)}" if old else "new"
        print(f"  {id_:20}{was:>8}  now {sum(passed)} of {len(passed)}")


def parse(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="evals.run", description=__doc__)
    parser.add_argument("requests", nargs="*", help="ids or tags; by default all")
    parser.add_argument("--claude", default="claude", help="as for gridduet")
    parser.add_argument("--pi", default="pi", help="as for gridduet")
    parser.add_argument("--local", metavar="ADDRESS", help="server of a local model")
    parser.add_argument("--model", default="", help="which one of the local models")
    parser.add_argument(
        "--with-pi",
        action="store_true",
        help="Pi runs the local model, not Claude Code",
    )
    parser.add_argument("--all-tools", action="store_true", help="for a local model")
    parser.add_argument("--jobs", type=int, default=1, help="requests at the same time")
    parser.add_argument(
        "--repeat", type=int, default=1, help="a model is not always the same"
    )
    parser.add_argument("--timeout", type=int, default=600, help="seconds for each")
    parser.add_argument("--save", type=Path, help="keep the results and all calls")
    parser.add_argument("--compare", type=Path, help="with results saved before")
    return parser.parse_args(arguments)


def main() -> None:
    options = parse()
    logging.disable(logging.WARNING)
    for each in (signal.SIGINT, signal.SIGTERM):
        signal.signal(each, lambda *_: STOPPED.set())
    load_features()
    record_calls()
    results: list[Result] = []
    lock = threading.Lock()

    def one(request: Request) -> None:
        result = Trial(request, options).run()
        with lock:
            results.append(result)
            tell(result)
            if options.save:  # After each, because a local model can take hours.
                kept = {"results": [asdict(r) for r in results]}
                options.save.write_text(json.dumps(kept, indent=1, default=str))

    with ThreadPoolExecutor(options.jobs) as pool:
        list(pool.map(one, chosen(options.requests) * options.repeat))
    passed = sum(not r.problems for r in results)
    print(f"\n{passed} of {len(results)} did what was asked.")
    if options.compare:
        compare(results, options.compare)
    sys.exit(passed < len(results))


if __name__ == "__main__":
    main()
