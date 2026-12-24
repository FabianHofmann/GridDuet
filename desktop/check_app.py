"""Start the packaged app, wait until its window shows the GUI, and quit it.

Pass the program, for example `/usr/bin/pypsa-gui`. It needs a screen and `lsof`.
"""

import subprocess
import sys
import tempfile
import time
from collections.abc import Callable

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


def main() -> None:
    with tempfile.TemporaryDirectory() as workspace:
        app = subprocess.Popen([sys.argv[1], workspace])
        try:

            def python() -> str | None:
                children = output("pgrep", "-P", str(app.pid), "-f", "pypsa_gui.cli")
                return children[0] if children else None

            backend = wait_for("Python", python, 60)
            assert backend is not None
            wait_for("the window to show the GUI", lambda: holds(backend), 180)
        finally:
            app.terminate()
            app.wait(20)
        wait_for("Python to end", lambda: not output("ps", "-p", backend)[1:], 20)
    print("The app works.")


if __name__ == "__main__":
    main()
