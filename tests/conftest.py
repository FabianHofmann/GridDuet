import json
import socket
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from model_server import ModelServer
from preset_site import cache, site  # noqa: F401
from published_data import published  # noqa: F401
from websockets.sync.client import connect

from gridduet.cli import mcp_config
from gridduet.core import registry
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.runs import Actor
from gridduet.core.session import Session
from gridduet.features import load_features
from gridduet.transport.chat import chat_command
from gridduet.transport.pi import Pi
from gridduet.transport.security import Access
from gridduet.transport.server import build_app

load_features()
FAKE_CLAUDE = Path(__file__).with_name("fake_claude.py")
FAKE_PI = Path(__file__).with_name("fake_pi.py")


class Caller:
    def __init__(self, session: Session) -> None:
        self.session = session

    def __call__(self, action: str, /, actor: Actor = "human", **arguments: Any) -> Any:
        response = registry.call(self.session, action, arguments, actor)
        waits = isinstance(response, dict) and "confirmation_id" in response
        if not waits:
            # The frontend relies on the declared types.
            result = registry.ACTIONS[action].result
            result.validate_json(json.dumps(response), strict=True)
        return response

    def confirm(self, response: Any, approve: bool = True) -> Any:
        assert response["status"] == "waiting_for_confirmation"
        return registry.resolve(self.session, response["confirmation_id"], approve)

    def names(self, type_: str) -> set[str]:
        return set(self.session.network.c[CATALOGUE[type_].plural].static.index)

    def wait_for_run(self) -> None:
        deadline = time.monotonic() + 60
        while (run := self.session.run) and run.status in {"queued", "running"}:
            assert time.monotonic() < deadline
            time.sleep(0.05)


@pytest.fixture
def session(tmp_path: Path) -> Session:
    folder = tmp_path / "workspace"
    folder.mkdir()
    return Session(folder)


@pytest.fixture
def call(session: Session) -> Caller:
    return Caller(session)


class Server:
    def __init__(self, session: Session, command: list[str]) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.session = session
        self.access = Access(port)
        self.url = f"http://127.0.0.1:{port}"
        self.mcp_file = session.workspace.parent / "mcp.json"
        self.mcp_file.write_text(mcp_config(self.access))
        chat = chat_command([sys.executable, str(FAKE_CLAUDE)], str(self.mcp_file))
        small_file = session.workspace.parent / "small-mcp.json"
        small_file.write_text(mcp_config(self.access, "/mcp/small/"))
        small = chat_command([sys.executable, str(FAKE_CLAUDE)], str(small_file), True)
        pi = Pi(
            [sys.executable, str(FAKE_PI)],
            self.mcp_file,
            small_file,
            session.workspace.parent / "pi",
        )
        app = build_app(session, self.access, command, chat, small, pi)
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        self.uvicorn = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.uvicorn.run, daemon=True)

    def agent(self, token: str | None = None, path: str = "/mcp/") -> Client:
        token = token or self.access.agent_token
        return Client(StreamableHttpTransport(f"{self.url}{path}", auth=token))

    def websocket(self, path: str, **changes: Any) -> Any:
        options: dict[str, Any] = {
            "origin": self.url,
            "subprotocols": ["gridduet", self.access.human_token],
        }
        address = f"{self.url.replace('http', 'ws')}{path}"
        return connect(address, **(options | changes))

    def post(self, path: str, body: Any, **headers: str) -> httpx.Response:
        auth = {"Authorization": f"Bearer {self.access.human_token}"}
        return httpx.post(self.url + path, json=body, headers=auth | headers)


@pytest.fixture
def server(session: Session) -> Iterator[Server]:
    server = Server(session, ["sh"])
    server.thread.start()
    while not server.uvicorn.started:
        assert server.thread.is_alive()
        time.sleep(0.02)
    yield server
    server.uvicorn.should_exit = True
    server.thread.join(10)


@pytest.fixture
def models() -> Iterator[ModelServer]:
    server = ModelServer()
    yield server
    server.http.shutdown()
    server.http.server_close()
