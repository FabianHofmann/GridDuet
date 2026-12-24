"""Start the application."""

import argparse
import json
import os
import shlex
import signal
import sys
import tempfile
import webbrowser
from pathlib import Path

import uvicorn

from pypsa_gui.registry import call
from pypsa_gui.security import Access
from pypsa_gui.server import FRONTEND, build_app
from pypsa_gui.session import Session

HOST = "127.0.0.1"


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="pypsa-gui", description=__doc__)
    parser.add_argument("file", nargs="?", help="network file to open (.nc)")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--terminal",
        metavar="COMMAND",
        help="command for the terminal; {mcp} is the path of the MCP configuration "
        "(default: claude --mcp-config {mcp} --allowedTools mcp__pypsa)",
        default="claude --mcp-config {mcp} --allowedTools mcp__pypsa",
    )
    parser.add_argument(
        "--dev-origin",
        action="append",
        default=[],
        metavar="ORIGIN",
        help="also accept this origin, for example the Vite server",
    )
    return parser.parse_args()


def mcp_config(access: Access) -> str:
    server = {
        "type": "http",
        "url": f"http://{HOST}:{access.port}/mcp/",
        "headers": {"Authorization": f"Bearer {access.agent_token}"},
    }
    return json.dumps({"mcpServers": {"pypsa": server}}, indent=2)


def main() -> None:
    args = parse_arguments()
    if not args.workspace.is_dir():
        raise SystemExit(f"The workspace '{args.workspace}' is not a folder.")
    session = Session(args.workspace)
    if args.file:
        call(session, "load_network", {"path": args.file}, "human")
    access = Access(args.port, tuple(args.dev_origin))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    with tempfile.TemporaryDirectory(prefix="pypsa-gui-") as folder:
        config = Path(folder) / "mcp.json"
        config.touch(mode=0o600)
        config.write_text(mcp_config(access))
        command = [
            part.replace("{mcp}", str(config)) for part in shlex.split(args.terminal)
        ]
        app = build_app(session, access, command)

        url = f"http://{HOST}:{access.port}/#token={access.human_token}"
        if not FRONTEND.is_dir():
            print("The GUI is not built. Run: npm --prefix frontend run build")
        print(f"GUI:            {url}")
        print(f"MCP for agents: claude --mcp-config {config}", flush=True)
        if not args.no_browser and not os.environ.get("CI"):
            webbrowser.open(url)
        uvicorn.run(app, host=HOST, port=access.port, log_level="warning")


if __name__ == "__main__":
    main()
