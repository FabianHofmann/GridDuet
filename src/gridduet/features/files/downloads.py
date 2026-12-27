"""Download presets once and keep them in a cache."""

import hashlib
import os
import tempfile
import threading
import time
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.files.presets import Preset

ONE_DAY = 24 * 60 * 60


class Cancelled(Exception):
    """The download is not wanted any more."""


@dataclass
class Running:
    """A download, as those see it who wait for its end."""

    cancelled: threading.Event = field(default_factory=threading.Event)
    ended: threading.Event = field(default_factory=threading.Event)
    is_cancelled: bool = False
    problem: str | None = None


def folder() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(cache) / "gridduet" / "networks"


def file_of(preset: Preset) -> Path:
    # Another version of a preset is another file.
    return folder() / f"{preset.id}-{preset.sha256[:8]}.nc"


class Downloads:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running: dict[tuple[int, str], Running] = {}

    def start(self, s: Session, preset: Preset) -> Running | None:
        """Download it in the background. None if it is there already."""
        key = (id(s), preset.id)
        with self.lock:
            if key in self.running:
                return self.running[key]
            if file_of(preset).is_file():
                return None
            running = self.running[key] = Running()
        threading.Thread(
            target=self._follow, args=(s, preset, running), daemon=True
        ).start()
        return running

    def find(self, s: Session, preset: Preset) -> Running | None:
        return self.running.get((id(s), preset.id))

    def discard(self, s: Session, preset: Preset) -> None:
        """Stop the download, or delete what it has brought."""
        running = self.find(s, preset)
        if running is not None:
            running.cancelled.set()
        file_of(preset).unlink(missing_ok=True)

    def _follow(self, s: Session, preset: Preset, running: Running) -> None:
        def show(progress: float | None) -> None:
            with s.lock:
                downloads = {k: v for k, v in s.downloads.items() if k != preset.id}
                if progress is not None:
                    downloads[preset.id] = {"name": preset.name, "progress": progress}
                s.downloads = downloads
            s.publish()

        try:
            show(0)
            shown = 0.0
            received = 0
            for size in fetch(preset, running.cancelled):
                received += size
                progress = min(1.0, received / preset.size)
                if progress - shown >= 0.01:
                    shown = progress
                    show(progress)
        except Cancelled:
            running.is_cancelled = True
        except httpx.HTTPError as error:
            reason = str(error) or type(error).__name__
            running.problem = f"'{preset.name}' cannot be downloaded: {reason}"
        except Exception as error:
            running.problem = str(error) or type(error).__name__
        finally:
            with self.lock:
                del self.running[id(s), preset.id]
            show(None)
            running.ended.set()


def fetch(preset: Preset, cancelled: threading.Event) -> Iterator[int]:
    """Put the file into the cache, and yield how many bytes each part of it had."""
    target = file_of(preset)
    target.parent.mkdir(parents=True, exist_ok=True)
    # What a killed server has left is of no use. Another one may still download.
    for old in target.parent.glob("*.partial"):
        if time.time() - old.stat().st_mtime > ONE_DAY:
            old.unlink(missing_ok=True)
    # The bytes count as they come, so the server must not compress them.
    headers = {"Accept-Encoding": "identity"}
    unpack = None
    if preset.start is not None:
        last = preset.start + preset.size - 1
        headers["Range"] = f"bytes={preset.start}-{last}"
        unpack = zlib.decompressobj(-zlib.MAX_WBITS)
    found = hashlib.sha256()
    descriptor, name = tempfile.mkstemp(suffix=".partial", dir=target.parent)
    partial = Path(name)
    try:
        with (
            os.fdopen(descriptor, "wb") as output,
            httpx.stream(
                "GET", preset.url, headers=headers, follow_redirects=True, timeout=30
            ) as response,
        ):
            response.raise_for_status()
            if unpack and response.status_code != httpx.codes.PARTIAL_CONTENT:
                raise ActionError(f"The server of '{preset.name}' sends no parts.")
            for part in response.iter_raw(1 << 18):
                if cancelled.is_set():
                    raise Cancelled
                data = unpack.decompress(part) if unpack else part
                found.update(data)
                output.write(data)
                yield len(part)
        if found.hexdigest() != preset.sha256:
            raise ActionError(
                f"The download of '{preset.name}' is not the expected file."
            )
        if cancelled.is_set():
            raise Cancelled
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
