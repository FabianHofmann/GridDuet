"""Start the application."""

import argparse
import contextlib
import json
import os
import shlex
import signal
import socket
import sys
import tempfile
import threading
import webbrowser
from pathlib import Path

import uvicorn

from gridduet.core.model import default_file
from gridduet.core.model import load as load_model
from gridduet.core.registry import call
from gridduet.core.session import Session
from gridduet.features import load_features
from gridduet.transport.chat import chat_command
from gridduet.transport.pi import Pi
from gridduet.transport.security import Access
from gridduet.transport.server import FRONTEND, build_app
from gridduet.transport.shell import runnable

HOST = "127.0.0.1"


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="gridduet", description=__doc__)
    parser.add_argument("file", nargs="?", help="network file to open (.nc)")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument(
        "--port", type=int, default=8765, help="0 picks a free port (default: 8765)"
    )
    parser.add_argument(
        "--any-port", action="store_true", help="pick a free port if this one is used"
    )
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--stop-with-stdin",
        action="store_true",
        help="stop when the standard input closes, for a parent process",
    )
    parser.add_argument(
        "--terminal",
        metavar="COMMAND",
        help="command for the terminal; {mcp} is the path of the MCP configuration "
        "(default: claude --mcp-config {mcp} --allowedTools mcp__pypsa)",
        default="claude --mcp-config {mcp} --allowedTools mcp__pypsa",
    )
    parser.add_argument(
        "--pi",
        metavar="COMMAND",
        help="Pi for the chat, if you choose it there (default: pi)",
        default="pi",
    )
    parser.add_argument(
        "--claude",
        metavar="COMMAND",
        help="Claude Code for the chat, for example 'claude --model sonnet' "
        "(default: claude)",
        default="claude",
    )
    parser.add_argument(
        "--dev-origin",
        action="append",
        default=[],
        metavar="ORIGIN",
        help="also accept this origin, for example the Vite server",
    )
    return parser.parse_args()


def mcp_config(access: Access, path: str = "/mcp/") -> str:
    server = {
        "type": "http",
        "url": f"http://{HOST}:{access.port}{path}",
        "headers": {"Authorization": f"Bearer {access.agent_token}"},
    }
    return json.dumps({"mcpServers": {"pypsa": server}}, indent=2)


def listen(port: int, or_any: bool = False) -> socket.socket:
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind((HOST, port))
        listener.listen()
    except OSError as error:
        if or_any:
            listener.close()
            return listen(0)
        raise SystemExit(f"Cannot use port {port}: {error.strerror}.") from error
    return listener


def terminal_command(template: str, config: Path) -> list[str]:
    return runnable(
        [part.replace("{mcp}", str(config)) for part in shlex.split(template)]
    )


def stop_with_stdin(server: uvicorn.Server) -> None:
    def wait() -> None:
        # Without the buffer of sys.stdin, whose lock would block the interpreter
        # at its end while this thread still waits.
        while os.read(sys.stdin.fileno(), 4096):
            pass
        server.should_exit = True

    threading.Thread(target=wait, daemon=True).start()


def main() -> None:
    args = parse_arguments()
    if not args.workspace.is_dir():
        raise SystemExit(f"The workspace '{args.workspace}' is not a folder.")
    load_features()
    session = Session(args.workspace, preview=True)
    session.model = load_model(default_file())
    if args.file:
        call(session, "load_network", {"path": args.file}, "human")
    listener = listen(args.port, args.any_port)
    access = Access(listener.getsockname()[1], tuple(args.dev_origin))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    with tempfile.TemporaryDirectory(prefix="gridduet-") as folder:
        config = Path(folder) / "mcp.json"
        config.touch(mode=0o600)
        config.write_text(mcp_config(access))
        small_config = Path(folder) / "small-mcp.json"
        small_config.touch(mode=0o600)
        small_config.write_text(mcp_config(access, "/mcp/small/"))
        app = build_app(
            session,
            access,
            terminal_command(args.terminal, config),
            chat_command(shlex.split(args.claude), str(config)),
            chat_command(shlex.split(args.claude), str(small_config), small=True),
            Pi(shlex.split(args.pi), config, small_config, Path(folder) / "pi"),
        )
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=3)
        )
        if args.stop_with_stdin:
            stop_with_stdin(server)

        url = f"http://{HOST}:{access.port}/#token={access.human_token}"
        if not FRONTEND.is_dir():
            print("The GUI is not built. Run: npm --prefix frontend run build")
        print(f"GUI:            {url}")
        print(f"MCP for agents: claude --mcp-config {config}", flush=True)
        if not args.no_browser and not os.environ.get("CI"):
            webbrowser.open(url)
        with contextlib.suppress(KeyboardInterrupt):
            server.run(sockets=[listener])


if __name__ == "__main__":
    main()
