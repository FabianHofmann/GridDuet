import json
import os
import signal
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from gridduet.cli import listen, terminal_command


@pytest.mark.parametrize("stop", ["signal", "stdin"])
def test_start_prints_access_and_stop_cleans_up(tmp_path: Path, stop: str) -> None:
    options = ["--no-browser", "--port", "0", "--stop-with-stdin"]
    process = subprocess.Popen(
        [sys.executable, "-I", "-m", "gridduet.cli", *options],
        cwd=tmp_path,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    assert process.stdin is not None
    lines = {}
    while "MCP for agents" not in lines:
        key, _, value = process.stdout.readline().partition(":")
        lines[key] = value.strip()
    config = Path(lines["MCP for agents"].split()[-1])
    server = json.loads(config.read_text())["mcpServers"]["pypsa"]
    agent_token = server["headers"]["Authorization"].removeprefix("Bearer ")
    assert config.stat().st_mode & 0o777 == 0o600
    assert lines["GUI"].startswith(server["url"].replace("mcp/", "#token="))
    assert agent_token not in lines["GUI"]

    if stop == "signal":
        process.terminate()
    else:
        process.stdin.close()
    process.wait(15)
    assert process.returncode != -signal.SIGABRT
    assert not config.exists()


def test_a_used_port_is_reported(tmp_path: Path) -> None:
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = str(other.getsockname()[1])
        command = [
            sys.executable,
            "-m",
            "gridduet.cli",
            "--no-browser",
            "--port",
            port,
        ]
        result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 1
    assert f"Cannot use port {port}" in result.stderr


def test_another_port_is_used_if_that_is_fine() -> None:
    with listen(0) as other:
        port = other.getsockname()[1]
        with listen(port, or_any=True) as free:
            assert free.getsockname()[1] not in {0, port}
    with listen(port, or_any=True) as same:
        assert same.getsockname()[1] == port


def test_terminal_finds_a_command_only_the_login_shell_knows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "mcp.json"
    monkeypatch.setenv("SHELL", "/bin/sh")
    assert terminal_command("cat {mcp}", config) == ["cat", str(config)]
    hidden = tmp_path / "bin"
    hidden.mkdir()
    (hidden / "agent").write_text('#!/bin/sh\necho "got $1"\n')
    (hidden / "agent").chmod(0o755)
    (tmp_path / ".profile").write_text(f'PATH="{hidden}:$PATH"\n')
    result = subprocess.run(
        terminal_command("agent {mcp}", config),
        env=os.environ | {"HOME": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert result.stdout == f"got {config}\n"
