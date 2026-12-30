"""Serve the GUI, the actions and the MCP endpoint from one local process."""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.staticfiles import StaticFiles
from fastmcp.utilities.lifespan import combine_lifespans
from pydantic import BaseModel
from starlette.responses import Response
from starlette.types import Scope
from starlette.websockets import WebSocketDisconnect

from gridduet.core import registry
from gridduet.core.grid import ActionError, Json
from gridduet.core.session import Session
from gridduet.transport.chat import Chat, serve_chat
from gridduet.transport.mcp import build_mcp, build_small_mcp
from gridduet.transport.pi import Pi
from gridduet.transport.security import WEBSOCKET_PROTOCOL, Access, Guard
from gridduet.transport.terminal import serve_terminal
from gridduet.transport.voice import Speech, serve_voice

FRONTEND = Path(__file__).parents[1] / "static"
LOG_ENTRIES_SHOWN = 200


class Decision(BaseModel):
    approve: bool


def build_app(
    session: Session,
    access: Access,
    terminal_command: Sequence[str],
    chat_command: Sequence[str],
    small_chat_command: Sequence[str],
    pi: Pi,
) -> FastAPI:
    chat = Chat(session, chat_command, small_chat_command, pi)
    speech = Speech()
    mcp_app = build_mcp(session).http_app(path="/", stateless_http=True)
    small_mcp_app = build_small_mcp(session).http_app(path="/", stateless_http=True)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        loop = asyncio.get_running_loop()

        def follow() -> None:
            loop.call_soon_threadsafe(chat.follow_session)

        session.listeners.append(follow)
        yield
        session.listeners.remove(follow)
        await chat.close()
        with session.lock:
            session.stop_runs()
            session.stop_downloads()

    app = FastAPI(
        title="GridDuet",
        lifespan=combine_lifespans(lifespan, mcp_app.lifespan, small_mcp_app.lifespan),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(Guard, access=access)

    @app.post("/api/actions/{name}")
    def run_action(name: str, arguments: Json) -> Any:
        try:
            return registry.call(session, name, arguments, "human")
        except ActionError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/confirmations/{confirmation_id}")
    def decide(confirmation_id: str, decision: Decision) -> Any:
        try:
            return registry.resolve(session, confirmation_id, decision.approve)
        except ActionError as error:
            raise HTTPException(422, str(error)) from error

    @app.websocket("/ws/events")
    async def events(websocket: WebSocket) -> None:
        await websocket.accept(WEBSOCKET_PROTOCOL)
        await send_events(websocket, session)

    @app.websocket("/ws/terminal")
    async def terminal(websocket: WebSocket) -> None:
        await websocket.accept(WEBSOCKET_PROTOCOL)
        await serve_terminal(websocket, terminal_command, session.workspace)

    @app.websocket("/ws/chat")
    async def talk(websocket: WebSocket) -> None:
        await websocket.accept(WEBSOCKET_PROTOCOL)
        await serve_chat(websocket, chat)

    @app.websocket("/ws/voice")
    async def voice(websocket: WebSocket) -> None:
        await websocket.accept(WEBSOCKET_PROTOCOL)
        await serve_voice(websocket, chat, speech)

    app.mount("/mcp/small", small_mcp_app)
    app.mount("/mcp", mcp_app)
    if FRONTEND.is_dir():
        app.mount("/", Page(directory=FRONTEND, html=True))
    return app


class Page(StaticFiles):
    """The built frontend. After an update, the browser must not show the old one."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        # The names of the assets change with their content.
        if not path.startswith("assets/"):
            response.headers["Cache-Control"] = "no-cache"
        return response


def read_view(session: Session, text: str) -> None:
    """The page says what it shows, for the agent."""
    with contextlib.suppress(ValueError):
        message = json.loads(text)
        if isinstance(message, dict) and isinstance(message.get("view"), dict):
            session.view = message["view"]


async def send_events(websocket: WebSocket, session: Session) -> None:
    loop = asyncio.get_running_loop()
    changed = asyncio.Event()

    def notify() -> None:
        loop.call_soon_threadsafe(changed.set)

    def read_state() -> Json:
        arguments = {"log_entries": LOG_ENTRIES_SHOWN}
        return registry.call(session, "get_state", arguments, "human")

    async def push() -> None:
        while True:
            changed.clear()
            await websocket.send_json(await asyncio.to_thread(read_state))
            await changed.wait()

    async def until_closed() -> None:
        while True:
            read_view(session, await websocket.receive_text())

    session.listeners.append(notify)
    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(push())
            group.create_task(until_closed())
    except* WebSocketDisconnect:
        pass
    finally:
        session.listeners.remove(notify)
        session.view = {}
