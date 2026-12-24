import json
import socket
import subprocess
import sys
from pathlib import Path


def test_start_prints_access_and_stop_removes_the_token_file(tmp_path: Path) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = str(probe.getsockname()[1])
    process = subprocess.Popen(
        [sys.executable, "-m", "pypsa_gui.cli", "--no-browser", "--port", port],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    lines = {}
    while "MCP for agents" not in lines:
        key, _, value = process.stdout.readline().partition(":")
        lines[key] = value.strip()
    config = Path(lines["MCP for agents"].split()[-1])
    server = json.loads(config.read_text())["mcpServers"]["pypsa"]
    agent_token = server["headers"]["Authorization"].removeprefix("Bearer ")
    assert config.stat().st_mode & 0o777 == 0o600
    assert lines["GUI"].startswith(f"http://127.0.0.1:{port}/#token=")
    assert agent_token not in lines["GUI"]

    with socket.socket() as client:
        client.settimeout(1)
        while client.connect_ex(("127.0.0.1", int(port))):
            assert process.poll() is None
    process.terminate()
    process.wait(15)
    assert not config.exists()
