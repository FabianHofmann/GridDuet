"""Check every request before it reaches the application."""

import secrets
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

WEBSOCKET_PROTOCOL = "pypsa-gui"
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "connect-src 'self' {sockets} https://tiles.openfreemap.org",
        "img-src 'self' data: blob: https://tiles.openfreemap.org",
        "style-src 'self' 'unsafe-inline'",
        "worker-src 'self' blob:",
        "frame-ancestors 'none'",
        "base-uri 'none'",
        "form-action 'none'",
    ]
)


@dataclass(frozen=True)
class Access:
    """The two tokens and the addresses that may use them."""

    port: int
    extra_origins: tuple[str, ...] = ()
    human_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    agent_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))

    @property
    def origins(self) -> set[str]:
        hosts = ("127.0.0.1", "localhost")
        return {f"http://{h}:{self.port}" for h in hosts} | set(self.extra_origins)

    @property
    def hosts(self) -> set[str]:
        return {urlsplit(origin).netloc for origin in self.origins}

    @property
    def content_security_policy(self) -> str:
        sockets = " ".join(f"ws://{host}" for host in sorted(self.hosts))
        return CONTENT_SECURITY_POLICY.format(sockets=sockets)

    def problem(self, scope: Scope) -> tuple[int, str] | None:
        headers = Headers(scope=scope)
        is_websocket = scope["type"] == "websocket"
        origin = headers.get("origin")
        if headers.get("host") not in self.hosts:
            return 403, "This host name is not allowed."
        if origin not in self.origins and (origin is not None or is_websocket):
            return 403, "This origin is not allowed."

        path = scope["path"]
        if path == "/mcp" or path.startswith("/mcp/"):
            expected = self.agent_token
        elif is_websocket or path.startswith("/api/"):
            expected = self.human_token
        else:
            return None
        if is_websocket:
            protocols = headers.get("sec-websocket-protocol", "").split(",")
            given = protocols[-1].strip()
        else:
            given = headers.get("authorization", "").removeprefix("Bearer ")
        if not secrets.compare_digest(given.encode(), expected.encode()):
            return 401, "A valid token is required."
        return None


class Guard:
    """ASGI middleware that enforces `Access` for HTTP and WebSocket."""

    def __init__(self, app: ASGIApp, access: Access) -> None:
        self.app = app
        self.access = access

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        problem = self.access.problem(scope)
        if problem is None:
            return await self.app(scope, receive, self.with_headers(send))
        if scope["type"] == "websocket":
            await receive()
            return await send({"type": "websocket.close", "code": 1008})
        status, text = problem
        headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
        response = PlainTextResponse(text, status, headers)
        return await response(scope, receive, send)

    def with_headers(self, send: Send) -> Send:
        policy = self.access.content_security_policy.encode()

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    *message.get("headers", []),
                    (b"content-security-policy", policy),
                    (b"referrer-policy", b"no-referrer"),
                    (b"x-content-type-options", b"nosniff"),
                ]
            await send(message)

        return wrapped
