import io
import time
import weakref
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pypsa
import pytest
from preset_site import Site

from gridduet.core import downloads as core_downloads
from gridduet.core import parts
from gridduet.core.downloads import asked_to_wait
from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.files import actions, downloads
from gridduet.features.files.downloads import file_of, folder
from gridduet.features.files.presets import PRESETS, Preset, place_buses


def preset() -> Preset:
    return actions.PRESETS["model_energy"]


def wait_until(is_so: Any) -> None:
    end = time.monotonic() + 20
    while not is_so():
        assert time.monotonic() < end
        time.sleep(0.02)


def listed(call: Any) -> Any:
    return next(p for p in call("list_presets") if p["id"] == "model_energy")


def ready(call: Any) -> Any:
    """Wait like the agent does."""
    return call("get_state", wait=20, actor="agent")


def test_open_a_preset(call: Any, session: Session, site: Site) -> None:
    assert not listed(call)["is_downloaded"]
    assert call("open_preset", preset="model_energy", actor="agent")["problem"] is None
    state = ready(call)
    assert state["downloads"] == {}
    network = state["network"]
    assert network["name"] == "Constant power from wind and sun"
    # Nothing would be lost, so closing it asks for nothing.
    assert not network["unsaved_changes"]
    assert network["path"] is None
    assert session.network.buses.at["Nowhere H2", "y"] == 51.0
    assert listed(call)["is_downloaded"]
    assert [(e["summary"], e["actor"]) for e in state["log"]] == [
        ("Download 'Constant power from wind and sun'", "agent"),
        ("Opened 'Constant power from wind and sun'", "agent"),
    ]

    call("open_preset", preset="model_energy")
    ready(call)
    assert len(site.requests) == 1
    assert len(session.documents) == 2


def in_archive(site: Site, monkeypatch: pytest.MonkeyPatch) -> int:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr("other.txt", "something else" * 100)
        zipped.writestr("network.nc", site.content)
        info = zipped.getinfo("network.nc")
        zipped.writestr("last.txt", "something else" * 100)
    site.content = archive.getvalue()
    start = info.header_offset + 30 + len(info.filename)
    packed = replace(preset(), start=start, size=info.compress_size)
    monkeypatch.setitem(actions.PRESETS, packed.id, packed)
    return start


@pytest.mark.parametrize("is_packed", [False, True])
def test_go_on_after_a_broken_connection(
    call: Any,
    session: Session,
    site: Site,
    monkeypatch: pytest.MonkeyPatch,
    is_packed: bool,
) -> None:
    first = in_archive(site, monkeypatch) if is_packed else 0
    last = first + preset().size - 1 if is_packed else ""
    site.breaks = site.refusals = 1
    call("open_preset", preset="model_energy")
    assert ready(call)["downloads"] == {}
    assert "Nowhere" in session.network.buses.index
    assert site.requests[0] == (f"bytes={first}-{last}" if is_packed else None)
    assert len(site.requests) > 1
    for wanted in site.requests[1:]:
        assert wanted and wanted.endswith(f"-{last}")


@pytest.mark.parametrize("is_edit", [True, False])
def test_nobody_loses_the_place(
    call: Any, session: Session, site: Site, is_edit: bool
) -> None:
    site.go_on.clear()
    call("open_preset", preset="model_energy")
    # Two that wait for the same get one network.
    call("open_preset", preset="model_energy", actor="agent")
    edit = {"type": "Bus", "name": "Munich", "values": {"x": 1.0}}
    if is_edit:
        call("update_components", components=[edit])
    else:
        call("rename_network", network=session.document.id, name="Mine")
        session.document.name = "Six German cities"
        session.note("report", ["A block"])
    site.go_on.set()
    state = ready(call)
    assert state["network"]["name"] == "Six German cities"
    assert [n["name"] for n in state["networks"]][1:] == [
        "Constant power from wind and sun"
    ]
    assert len(site.requests) == 1
    assert "in Cases" in state["log"][-1]["summary"]


def test_open_several_at_once(
    call: Any, session: Session, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """netCDF crashes the process if two threads use it at once."""
    ids = list(PRESETS)[:6]
    for id_ in ids:
        same = replace(preset(), id=id_, name=id_)
        monkeypatch.setitem(actions.PRESETS, id_, same)
        file_of(same).parent.mkdir(parents=True, exist_ok=True)
        file_of(same).write_bytes(site.content)
    for id_ in ids:
        call("open_preset", preset=id_)
    for number in range(3):
        call("save_network", path=f"{number}.nc")
    wait_until(lambda: not session.downloads)
    assert {d.name for d in session.documents} >= set(ids)


def test_cancel_and_delete_a_download(call: Any, session: Session, site: Site) -> None:
    site.go_on.clear()
    call("open_preset", preset="model_energy")
    wait_until(lambda: site.requests)
    call("discard_download", preset="model_energy")
    # It is gone at once, also if the server says nothing.
    assert ready(call)["downloads"] == {}
    site.go_on.set()
    wait_until(lambda: list(folder().iterdir()) == [])
    assert ready(call)["network"]["name"] == "Six German cities"

    call("open_preset", preset="model_energy")
    ready(call)
    assert file_of(preset()).is_file()
    call("discard_download", preset="model_energy")
    assert not file_of(preset()).exists()
    assert "Nowhere" in session.network.buses.index


def test_say_what_failed(
    call: Any, session: Session, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    def problem() -> str:
        call("open_preset", preset="model_energy")
        state = ready(call)
        assert state["log"][-1]["outcome"] == "failed"
        assert state["network"]["name"] == "Six German cities"
        failed = state["downloads"]["model_energy"]
        assert failed["status"] == "failed"
        return str(failed["problem"])

    good, site.content = site.content, site.content[:-1] + b"?"
    assert "not the expected file" in problem()
    assert list(folder().iterdir()) == []

    # A file that cannot be read now, for example without enough memory, stays.
    site.content = good
    with monkeypatch.context() as patch:
        patch.setattr(downloads.parts, "load", lambda _: 1 / 0)
        assert "division" in problem()
    call("discard_download", preset="model_energy")
    assert call("get_state")["downloads"] == {}
    assert file_of(preset()).is_file()
    call("discard_download", preset="model_energy")
    assert not file_of(preset()).exists()
    site.server.shutdown()
    site.server.server_close()
    monkeypatch.setattr(core_downloads, "TRIES", 1)
    assert "cannot be downloaded" in problem()
    with pytest.raises(ActionError, match="no preset 'x'"):
        call("open_preset", preset="x")


def test_an_error_while_reading_keeps_nothing_open(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Closing the file later, without the lock, could crash another thread."""

    class File:
        itself: Any

    files: list[Any] = []

    def fail(_: Any) -> None:
        file = File()
        file.itself = file
        files.append(weakref.ref(file))
        raise MemoryError

    monkeypatch.setattr(parts.pypsa, "Network", fail)
    with pytest.raises(OSError, match="MemoryError") as caught:
        parts.load(tmp_path / "a.nc")
    assert caught.value.__context__ is None
    assert files[0]() is None


@pytest.mark.parametrize(
    ("asked", "seconds"), [("7", 7), ("900", 60), ("", 0), ("Mon, 1 Jan", 0)]
)
def test_wait_as_long_as_a_busy_server_asks(asked: str, seconds: int) -> None:
    request = httpx.Request("GET", "https://example.org")
    response = httpx.Response(429, headers={"Retry-After": asked}, request=request)
    error = httpx.HTTPStatusError("", request=request, response=response)
    assert asked_to_wait(error) == seconds


def test_presets_are_complete() -> None:
    for id_, each in PRESETS.items():
        assert each.id == id_
        assert each.url.startswith("https://")
        assert each.source.startswith("https://")
        is_fixed = "/latest/" not in each.url
        assert is_fixed == (each.sha256 is not None)
        assert each.sha256 is None or len(each.sha256) == 64
        assert each.url.endswith(".zip") == (each.start is not None)
    names = [each.name for each in PRESETS.values()]
    assert len(set(names)) == len(names)


def test_only_buses_without_a_place_get_one() -> None:
    n = pypsa.Network()
    n.add("Bus", "A", x=1.0, y=2.0)
    n.add("Bus", "A heat", location="A")
    n.add("Bus", "Air", location="Europe")
    n.add("Bus", "B", x=3.0, y=4.0, location="A")
    place_buses(n)
    assert n.buses.loc["A heat", ["x", "y"]].tolist() == [1, 2]
    assert n.buses.loc["Air", ["x", "y"]].tolist() == [0, 0]
    assert n.buses.loc["B", ["x", "y"]].tolist() == [3, 4]
