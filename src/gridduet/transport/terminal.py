"""Connect a WebSocket to a real terminal."""

import asyncio
import contextlib
import fcntl
import json
import os
import pty
import signal
import struct
import subprocess
import sys
import termios
from collections.abc import Sequence
from pathlib import Path

from starlette.websockets import WebSocket, WebSocketDisconnect

TAKE_TERMINAL = (
    "import fcntl, os, sys, termios;"
    "fcntl.ioctl(0, termios.TIOCSCTTY, 0);"
    "os.execvp(sys.argv[1], sys.argv[1:])"
)
CHUNK = 65536


def resize(fd: int, rows: int, cols: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def start(command: Sequence[str], folder: Path) -> tuple[int, subprocess.Popen[bytes]]:
    controller, terminal = pty.openpty()
    try:
        process = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", TAKE_TERMINAL, *command],
            stdin=terminal,
            stdout=terminal,
            stderr=terminal,
            cwd=folder,
            env=os.environ | {"TERM": "xterm-256color", "COLORTERM": "truecolor"},
            start_new_session=True,
        )
    finally:
        os.close(terminal)
    return controller, process


async def send_output(websocket: WebSocket, fd: int) -> None:
    loop = asyncio.get_running_loop()
    while True:
        try:
            data = await loop.run_in_executor(None, os.read, fd, CHUNK)
        except OSError:
            return
        if not data:
            return
        await websocket.send_bytes(data)


async def write_input(websocket: WebSocket, fd: int) -> None:
    loop = asyncio.get_running_loop()
    while True:
        message = json.loads(await websocket.receive_text())
        if "resize" in message:
            resize(fd, *message["resize"])
        else:
            data = message["input"].encode()
            while data:
                written = await loop.run_in_executor(None, os.write, fd, data)
                data = data[written:]


async def serve_terminal(
    websocket: WebSocket, command: Sequence[str], folder: Path
) -> None:
    fd, process = start(command, folder)
    tasks = [
        asyncio.create_task(send_output(websocket, fd)),
        asyncio.create_task(write_input(websocket, fd)),
    ]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGHUP)
        try:
            await asyncio.to_thread(process.wait, 3)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            await asyncio.to_thread(process.wait)
        for task in tasks:
            task.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        os.close(fd)
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await websocket.close()
    for result in results:
        if isinstance(result, Exception) and not isinstance(
            result, WebSocketDisconnect
        ):
            raise result
