"""Start the packaged app, wait until its window shows the GUI, and quit it.
Then start it again, to see that it still knows the look that was chosen.

Pass the program, for example `/usr/bin/gridduet`. It needs a screen and `lsof`.
"""

import asyncio
import json
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastmcp import Client

HOLDS_FOR = 12
"""Seconds. Only the WebSocket of a page that works stays open for this long."""


def output(*command: str) -> list[str]:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    return result.stdout.split("\n")[:-1]


def wait_for[T](what: str, check: Callable[[], T], seconds: float) -> T:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := check():
            return found
        time.sleep(0.5)
    raise SystemExit(f"Waited {seconds:.0f} seconds for {what}.")


def connections(process: str) -> set[str]:
    """The addresses of the pages that are connected to the process."""
    lines = output("lsof", "-a", "-nP", "-p", process, "-iTCP", "-sTCP:ESTABLISHED")
    return {line.split("TCP ")[1] for line in lines[1:]}


def holds(process: str) -> bool:
    before = connections(process)
    time.sleep(HOLDS_FOR if before else 0)
    return bool(before & connections(process))


def ask(process: str, tool: str, **arguments: Any) -> Any:
    """Call a tool of the app as its agent does."""
    listening = output("lsof", "-a", "-nP", "-p", process, "-iTCP", "-sTCP:LISTEN")
    port = listening[1].split(":")[-1].split()[0]
    files = Path(tempfile.gettempdir()).glob("gridduet-*/mcp.json")
    config = next(text for f in files if f":{port}/" in (text := f.read_text()))

    async def call() -> Any:
        async with Client(json.loads(config)) as client:
            result = await client.call_tool(tool, arguments)
            return json.loads(result.content[0].text)

    return asyncio.run(call())


def theme(process: str) -> str | None:
    view = ask(process, "get_state").get("view") or {}
    return view.get("theme", {}).get("chosen")


def run(workspace: str, use: Callable[[str], None]) -> None:
    app = subprocess.Popen([sys.argv[1], workspace])
    try:

        def python() -> str | None:
            children = output("pgrep", "-P", str(app.pid), "-f", "gridduet.cli")
            return children[0] if children else None

        backend = wait_for("Python", python, 60)
        assert backend is not None
        wait_for("the window to show the GUI", lambda: holds(backend), 180)
        use(backend)
    finally:
        app.terminate()
        app.wait(20)
    wait_for("Python to end", lambda: not output("ps", "-p", backend)[1:], 20)


def choose_dark(process: str) -> None:
    ask(process, "set_theme", theme="dark")
    wait_for("the dark look", lambda: theme(process) == "dark", 20)
    # The web view writes it to the disk a moment later.
    time.sleep(5)


def is_still_dark(process: str) -> None:
    chosen = wait_for("the look", lambda: theme(process), 20)
    if chosen != "dark":
        raise SystemExit(f"The app has forgotten the dark look: {chosen}.")
    ask(process, "set_theme", theme="system")
    wait_for("the usual look", lambda: theme(process) == "system", 20)
    time.sleep(5)


def main() -> None:
    with tempfile.TemporaryDirectory() as workspace:
        run(workspace, choose_dark)
        run(workspace, is_still_dark)
    print("The app works.")


if __name__ == "__main__":
    main()
