import socket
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
from websockets.sync.client import connect

from pypsa_gui import registry
from pypsa_gui.security import Access
from pypsa_gui.server import build_app
from pypsa_gui.session import Actor, Session


class Caller:
    def __init__(self, session: Session) -> None:
        self.session = session

    def __call__(self, action: str, /, actor: Actor = "human", **arguments: Any) -> Any:
        return registry.call(self.session, action, arguments, actor)

    def confirm(self, response: Any, approve: bool = True) -> Any:
        assert response["status"] == "waiting_for_confirmation"
        return registry.resolve(self.session, response["confirmation_id"], approve)


@pytest.fixture
def session(tmp_path: Path) -> Session:
    return Session(tmp_path)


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
        app = build_app(session, self.access, command)
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        self.uvicorn = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.uvicorn.run, daemon=True)

    def agent(self, token: str | None = None) -> Client:
        token = token or self.access.agent_token
        return Client(StreamableHttpTransport(f"{self.url}/mcp/", auth=token))

    def websocket(self, path: str, **changes: Any) -> Any:
        options: dict[str, Any] = {
            "origin": self.url,
            "subprotocols": ["pypsa-gui", self.access.human_token],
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
