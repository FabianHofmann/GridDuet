"""A server of the tests with a preset."""

import hashlib
import threading
from collections.abc import Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pypsa
import pytest

from gridduet.features.files import actions
from gridduet.features.files.downloads import folder
from gridduet.features.files.presets import PRESETS


class Site:
    """Serves one file, whole or in parts."""

    def __init__(self, content: bytes) -> None:
        self.content = content
        self.requests: list[str | None] = []
        self.breaks = 0
        """So often the connection ends in the middle."""
        self.refusals = 0
        """So often it answers after that with an error that passes."""
        self.go_on = threading.Event()
        self.go_on.set()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                wanted = self.headers.get("Range")
                site.requests.append(wanted)
                if site.refusals and not site.breaks:
                    site.refusals -= 1
                    self.send_error(503)
                    return
                content = site.content
                if wanted:
                    first, last = wanted.removeprefix("bytes=").split("-")
                    content = content[int(first) : int(last) + 1 if last else None]
                self.send_response(206 if wanted else 200)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                half = len(content) // 2
                self.wfile.write(content[:half])
                self.wfile.flush()
                if site.breaks:
                    site.breaks -= 1
                    self.close_connection = True
                    return
                site.go_on.wait(20)
                self.wfile.write(content[half:])

            def log_message(self, *_: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/file"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    return folder()


@pytest.fixture
def site(
    tmp_path: Path, cache: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Site]:
    """The preset 'model_energy' is a small network from a server of the test."""
    n = pypsa.Network(name="Some internal name")
    n.add("Bus", "Nowhere", x=9.0, y=51.0)
    n.add("Bus", "Nowhere H2", location="Nowhere")
    n.export_to_netcdf(tmp_path / "source.nc")
    content = (tmp_path / "source.nc").read_bytes()
    site = Site(content)
    preset = replace(
        PRESETS["model_energy"],
        url=site.url,
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )
    monkeypatch.setitem(actions.PRESETS, preset.id, preset)
    yield site
    site.go_on.set()
    site.server.shutdown()
