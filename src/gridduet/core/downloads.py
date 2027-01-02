"""Download a published file once.

It goes on where a connection broke, and is refused if it is not the expected one. A
`Follower` tells everyone how far a download is.
"""

import hashlib
import os
import tempfile
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path

import httpx

from gridduet.core.grid import ActionError
from gridduet.core.runs import Actor
from gridduet.core.session import Download, Session

LEFT_BEHIND = 60 * 60
"""Seconds after which a file that does not grow belongs to no download any more."""
TRIES = 5
"""So often without any progress, before a download fails."""


@dataclass(frozen=True)
class Remote:
    url: str
    size: int
    """Bytes to download."""
    sha256: str | None
    """None if the publisher still replaces the file."""
    start: int | None = None
    """The first byte of its compressed data in a ZIP archive."""


def cache(name: str) -> Path:
    """A folder for what can be downloaded again."""
    found = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(found) / "gridduet" / name


def begin(s: Session, id_: str, name: str, is_there: bool) -> threading.Event:
    """Note a download, and return what stops it. Needs the lock."""
    stop = s.download_stops[id_] = threading.Event()
    download: Download = {
        "name": name,
        "status": "opening" if is_there else "downloading",
        "progress": 0.0,
        "problem": None,
    }
    s.downloads = {**s.downloads, id_: download}
    return stop


def forget(s: Session, id_: str) -> None:
    """Stop it, or forget that it has failed. Needs the lock."""
    s.downloads = {k: v for k, v in s.downloads.items() if k != id_}
    # The thread may wait for a server that says nothing, so it ends some time later.
    s.download_stops.pop(id_).set()


@dataclass(frozen=True)
class Follower:
    """Runs beside the session, which others can use during the download."""

    s: Session
    id: str
    name: str
    action: str
    """The one that started it, for the log."""
    stop: threading.Event
    actor: Actor

    def tell(self, change: Callable[[], None]) -> bool:
        """False if the download was cancelled, and then nothing changes."""
        s = self.s
        with s.lock:
            if self.stop.is_set():
                return False
            before, s.actor = s.actor, self.actor
            try:
                change()
            finally:
                s.actor = before
        s.publish()
        return True

    def update(self, **changes: object) -> bool:
        return self.tell(lambda: self._set(changes))

    def _set(self, changes: dict[str, object]) -> None:
        new = {**self.s.downloads[self.id], **changes}
        self.s.downloads = {**self.s.downloads, self.id: new}  # type: ignore[dict-item]

    def fail(self, error: Exception) -> None:
        problem = str(error) or type(error).__name__
        if isinstance(error, httpx.HTTPError):
            problem = f"It cannot be downloaded: {problem}"

        def change() -> None:
            self._set({"status": "failed", "problem": problem})
            text = f"{self.name}: {problem}"
            self.s.record(self.action, "failed", text)

        self.tell(change)

    def fetch(self, files: dict[Path, Remote]) -> None:
        """Download those that are not there yet."""
        missing = {k: v for k, v in files.items() if not k.is_file()}
        total = sum(remote.size for remote in missing.values())
        progress, before = 0.0, 0
        for target, remote in missing.items():
            for received in fetch(remote, target, self.stop):
                if (before + received) / total - progress >= 0.01:
                    progress = (before + received) / total
                    self.update(progress=min(1.0, progress))
            before += remote.size
            if self.stop.is_set():
                return


def fetch(remote: Remote, target: Path, stop: threading.Event) -> Iterator[int]:
    """Put the file at its place, and yield how many bytes have come so far.

    It ends early without a file if `stop` is set.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    # What a killed server has left is of no use. Another one may still download.
    for old in target.parent.glob("*.partial"):
        if time.time() - old.stat().st_mtime > LEFT_BEHIND:
            old.unlink(missing_ok=True)
    unpack = None if remote.start is None else zlib.decompressobj(-zlib.MAX_WBITS)
    found = hashlib.sha256()
    received = 0
    descriptor, name = tempfile.mkstemp(suffix=".partial", dir=target.parent)
    partial = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            for part in receive(remote, stop):
                data = unpack.decompress(part) if unpack else part
                found.update(data)
                output.write(data)
                received += len(part)
                yield received
        if stop.is_set():
            return
        if remote.sha256 not in {None, found.hexdigest()}:
            raise ActionError("The download is not the expected file.")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def receive(remote: Remote, stop: threading.Event) -> Iterator[bytes]:
    """The bytes of a file. Where a connection breaks, another one goes on."""
    first = remote.start or 0
    last = "" if remote.start is None else first + remote.size - 1
    received = failed = 0
    version = None
    while True:
        # The bytes count as they come, so the server must not compress them.
        headers = {"Accept-Encoding": "identity"}
        if received or remote.start is not None:
            headers["Range"] = f"bytes={first + received}-{last}"
        if received and remote.sha256 is None and version:
            headers["If-Range"] = version
        try:
            with httpx.stream(
                "GET", remote.url, headers=headers, follow_redirects=True, timeout=30
            ) as response:
                response.raise_for_status()
                is_part = response.status_code == HTTPStatus.PARTIAL_CONTENT
                if "Range" in headers and not is_part:
                    raise ActionError(
                        "The server sent another file than before. Try again."
                        if received
                        else "The server does not send parts of a file."
                    )
                version = response.headers.get("ETag")
                for part in response.iter_raw():
                    if stop.is_set():
                        return
                    received += len(part)
                    failed = 0
                    yield part
            return
        except (httpx.TransportError, httpx.HTTPStatusError) as error:
            if remote.sha256 and received == remote.size:
                return
            if isinstance(error, httpx.HTTPStatusError):
                status = error.response.status_code
                if status != HTTPStatus.TOO_MANY_REQUESTS and status < 500:
                    raise
            failed += 1
            if failed == TRIES or stop.wait(max(failed, asked_to_wait(error))):
                raise


def asked_to_wait(error: httpx.HTTPError) -> int:
    """The seconds that a busy server asks for, up to a minute."""
    if not isinstance(error, httpx.HTTPStatusError):
        return 0
    seconds = error.response.headers.get("Retry-After", "")
    return min(60, int(seconds)) if seconds.isdecimal() else 0
