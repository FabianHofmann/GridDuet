"""Download presets once, keep them in a cache and open them."""

import gc
import hashlib
import os
import tempfile
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from http import HTTPStatus
from pathlib import Path

import httpx
import pypsa

from gridduet.core import parts
from gridduet.core.grid import ActionError
from gridduet.core.runs import Actor
from gridduet.core.session import Download, Session
from gridduet.features.files.presets import Preset, place_buses

LEFT_BEHIND = 60 * 60
"""Seconds after which a file that does not grow belongs to no download any more."""
TRIES = 5
"""So often without any progress, before a download fails."""


def folder() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(cache) / "gridduet" / "networks"


def file_of(preset: Preset) -> Path:
    # Another version of a preset is another file.
    return folder() / f"{preset.id}-{(preset.sha256 or 'latest')[:8]}.nc"


def start(s: Session, preset: Preset) -> Download:
    """Download a preset if it is not there yet, and open it. Needs the lock."""
    known = s.downloads.get(preset.id)
    if known is not None and known["status"] != "failed":
        return known
    stop = s.download_stops[preset.id] = threading.Event()
    download: Download = {
        "name": preset.name,
        "status": "opening" if file_of(preset).is_file() else "downloading",
        "progress": 0.0,
        "problem": None,
    }
    s.downloads = {**s.downloads, preset.id: download}
    threading.Thread(
        target=follow,
        args=(s, preset, stop, s.actor, work_on(s)),
        daemon=True,
    ).start()
    return download


def discard(s: Session, preset: Preset) -> None:
    """Stop the download, or delete what it has brought. Needs the lock."""
    known = s.downloads.get(preset.id)
    if known is not None:
        forget(s, preset)
        if known["status"] == "failed":
            # The file may be good, and too large only for the memory that was free.
            return
    file_of(preset).unlink(missing_ok=True)


def forget(s: Session, preset: Preset) -> None:
    s.downloads = {k: v for k, v in s.downloads.items() if k != preset.id}
    # The thread may wait for a server that says nothing, so it ends some time later.
    s.download_stops.pop(preset.id).set()


def work_on(s: Session) -> tuple[object, ...]:
    """Changes when someone goes on working on the shown network."""
    document = s.document
    proposal, run = document.proposal, document.run
    return (
        document.id,
        document.version,
        proposal and proposal.id,
        run and (run.id, run.status),
    )


def follow(
    s: Session,
    preset: Preset,
    stop: threading.Event,
    actor: Actor,
    work: tuple[object, ...],
) -> None:
    """Runs beside the session, which others can use during the download."""

    def tell(change: Callable[[], None]) -> bool:
        """False if the download was cancelled, and then nothing changes."""
        with s.lock:
            if stop.is_set():
                return False
            before, s.actor = s.actor, actor
            try:
                change()
            finally:
                s.actor = before
        s.publish()
        return True

    def update(**changes: object) -> Callable[[], None]:
        def change() -> None:
            new = {**s.downloads[preset.id], **changes}
            s.downloads = {**s.downloads, preset.id: new}  # type: ignore[dict-item]

        return change

    def fail(problem: str) -> None:
        def change() -> None:
            update(status="failed", problem=problem)()
            s.record("open_preset", "failed", f"Open '{preset.name}': {problem}")

        tell(change)

    def add() -> None:
        network = load(preset)
        place_buses(network)
        network.name = preset.name
        # Someone who has gone on working shall not find another network in its place.
        is_same = work == work_on(s) and not s.document.is_running
        if is_same:
            s.add_network(network, None)
        else:
            s.add_behind(network)
        forget(s, preset)
        where = "" if is_same else ", in Cases"
        s.record("open_preset", "done", f"Opened '{preset.name}'{where}")

    try:
        if not file_of(preset).is_file():
            progress = 0.0
            for received in fetch(preset, stop):
                if received / preset.size - progress >= 0.01:
                    progress = received / preset.size
                    tell(update(progress=min(1.0, progress)))
        if tell(update(status="opening", progress=1.0)):
            tell(add)
    except httpx.HTTPError as error:
        fail(f"It cannot be downloaded: {str(error) or type(error).__name__}")
    except Exception as error:
        fail(str(error) or type(error).__name__)


def load(preset: Preset) -> pypsa.Network:
    """Needs the lock, because netCDF crashes if two threads use it at once."""
    try:
        return parts.load(file_of(preset))
    except Exception as error:
        problem = str(error) or type(error).__name__
    # The first error is gone here, and would keep the file open until the lock is free.
    # A damaged file can also stay open in a cycle of objects.
    gc.collect()
    raise ActionError(problem)


def fetch(preset: Preset, stop: threading.Event) -> Iterator[int]:
    """Put the file into the cache, and yield how many bytes have come so far.

    It ends early without a file if `stop` is set.
    """
    target = file_of(preset)
    target.parent.mkdir(parents=True, exist_ok=True)
    # What a killed server has left is of no use. Another one may still download.
    for old in target.parent.glob("*.partial"):
        if time.time() - old.stat().st_mtime > LEFT_BEHIND:
            old.unlink(missing_ok=True)
    unpack = None if preset.start is None else zlib.decompressobj(-zlib.MAX_WBITS)
    found = hashlib.sha256()
    received = 0
    descriptor, name = tempfile.mkstemp(suffix=".partial", dir=target.parent)
    partial = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            for part in receive(preset, stop):
                data = unpack.decompress(part) if unpack else part
                found.update(data)
                output.write(data)
                received += len(part)
                yield received
        if stop.is_set():
            return
        if preset.sha256 not in {None, found.hexdigest()}:
            raise ActionError("The download is not the expected file.")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def receive(preset: Preset, stop: threading.Event) -> Iterator[bytes]:
    """The bytes of a preset. Where a connection breaks, another one goes on."""
    first = preset.start or 0
    last = "" if preset.start is None else first + preset.size - 1
    received = failed = 0
    version = None
    while True:
        # The bytes count as they come, so the server must not compress them.
        headers = {"Accept-Encoding": "identity"}
        if received or preset.start is not None:
            headers["Range"] = f"bytes={first + received}-{last}"
        if received and preset.sha256 is None and version:
            headers["If-Range"] = version
        try:
            with httpx.stream(
                "GET", preset.url, headers=headers, follow_redirects=True, timeout=30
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
            if preset.sha256 and received == preset.size:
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
