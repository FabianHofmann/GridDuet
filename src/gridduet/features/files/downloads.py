"""Download presets once, keep them in a cache and open them."""

import threading
from pathlib import Path

import pypsa

from gridduet.core import downloads, parts
from gridduet.core.downloads import Follower, cache, forget
from gridduet.core.session import Download, Session
from gridduet.features.files.presets import Preset, place_buses


def folder() -> Path:
    return cache("networks")


def file_of(preset: Preset) -> Path:
    # Another version of a preset is another file.
    return folder() / f"{preset.id}-{(preset.sha256 or 'latest')[:8]}.nc"


def start(s: Session, preset: Preset) -> Download:
    """Download a preset if it is not there yet, and open it. Needs the lock."""
    known = s.downloads.get(preset.id)
    if known is not None and known["status"] != "failed":
        return known
    stop = downloads.begin(s, preset.id, preset.name, file_of(preset).is_file())
    follower = Follower(
        s, preset.id, f"Open '{preset.name}'", "open_preset", stop, s.actor
    )
    threading.Thread(
        target=follow, args=(follower, preset, work_on(s)), daemon=True
    ).start()
    return s.downloads[preset.id]


def discard(s: Session, preset: Preset) -> None:
    """Stop the download, or delete what it has brought. Needs the lock."""
    known = s.downloads.get(preset.id)
    if known is not None:
        forget(s, preset.id)
        if known["status"] == "failed":
            # The file may be good, and too large only for the memory that was free.
            return
    file_of(preset).unlink(missing_ok=True)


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


def follow(follower: Follower, preset: Preset, work: tuple[object, ...]) -> None:
    s = follower.s

    def add(network: pypsa.Network) -> None:
        # Someone who has gone on working shall not find another network in its place.
        is_same = work == work_on(s) and not s.document.is_running
        if is_same:
            s.add_network(network, None)
        else:
            s.add_behind(network)
        forget(s, preset.id)
        where = "" if is_same else ", in Cases"
        s.record("open_preset", "done", f"Opened '{preset.name}'{where}")

    try:
        follower.fetch({file_of(preset): preset.remote})
        if follower.update(status="opening", progress=1.0):
            network = parts.load(file_of(preset))
            place_buses(network)
            network.name = preset.name
            follower.tell(lambda: add(network))
    except Exception as error:
        follower.fail(error)
