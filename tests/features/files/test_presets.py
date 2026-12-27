import io
import threading
import time
import zipfile
from dataclasses import replace
from typing import Any

import pypsa
import pytest
from preset_site import Site

from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.files import actions
from gridduet.features.files.downloads import file_of, folder
from gridduet.features.files.presets import PRESETS, Preset, place_buses


def preset() -> Preset:
    return actions.PRESETS["scigrid_de"]


def wait_until(is_so: Any) -> None:
    end = time.monotonic() + 20
    while not is_so():
        assert time.monotonic() < end
        time.sleep(0.02)


def listed(call: Any) -> Any:
    return next(p for p in call("list_presets") if p["id"] == "scigrid_de")


def test_open_a_preset(call: Any, session: Session, site: Site) -> None:
    assert not listed(call)["is_downloaded"]
    opened = call("open_preset", preset="scigrid_de", actor="agent")
    assert opened["status"] == "open"
    assert opened["network"]["name"] == "SciGRID, German grid"
    # Nothing would be lost, so closing it asks for nothing.
    assert not opened["network"]["unsaved_changes"]
    assert opened["network"]["path"] is None
    assert session.network.buses.at["Nowhere H2", "y"] == 51.0
    assert listed(call)["is_downloaded"]
    assert session.downloads == {}

    call("open_preset", preset="scigrid_de")
    assert len(site.requests) == 1
    assert len(session.documents) == 2


def test_one_file_of_an_archive(
    call: Any, session: Session, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr("other.txt", "something else" * 100)
        zipped.writestr("network.nc", site.content)
        info = zipped.getinfo("network.nc")
    site.content = archive.getvalue()
    start = info.header_offset + 30 + len(info.filename)
    packed = replace(preset(), start=start, size=info.compress_size)
    monkeypatch.setitem(actions.PRESETS, packed.id, packed)

    assert call("open_preset", preset=packed.id)["status"] == "open"
    assert site.requests == [f"bytes={start}-{start + info.compress_size - 1}"]
    assert "Nowhere" in session.network.buses.index


def test_wait_for_a_large_one(call: Any, session: Session, site: Site) -> None:
    site.go_on.clear()
    opened = call("open_preset", preset="scigrid_de", wait=0)
    assert opened["status"] == "downloading"
    assert opened["network"]["name"] == "Six German cities"
    wait_until(lambda: call("get_state")["downloads"])
    assert call("get_state")["downloads"]["scigrid_de"]["name"] == preset().name
    # Others can use the session meanwhile.
    call("new_network")

    site.go_on.set()
    assert call("open_preset", preset="scigrid_de")["status"] == "open"
    assert len(site.requests) == 1


def test_cancel_and_delete_a_download(call: Any, session: Session, site: Site) -> None:
    site.go_on.clear()
    call("open_preset", preset="scigrid_de", wait=0)
    answers: list[Any] = []
    waits = threading.Thread(
        target=lambda: answers.append(call("open_preset", preset="scigrid_de"))
    )
    waits.start()
    call("discard_download", preset="scigrid_de")
    site.go_on.set()
    waits.join(20)
    assert [each["status"] for each in answers] == ["cancelled"]
    assert session.downloads == {}
    assert list(folder().iterdir()) == []

    call("open_preset", preset="scigrid_de")
    assert file_of(preset()).is_file()
    call("discard_download", preset="scigrid_de")
    assert not file_of(preset()).exists()
    assert "Nowhere" in session.network.buses.index


def test_refuse_another_file(call: Any, session: Session, site: Site) -> None:
    site.content = site.content[:-1] + b"?"
    with pytest.raises(ActionError, match="not the expected file"):
        call("open_preset", preset="scigrid_de")
    assert list(folder().iterdir()) == []
    assert not session.downloads

    site.server.shutdown()
    site.server.server_close()
    with pytest.raises(ActionError, match="'SciGRID, German grid' cannot be down"):
        call("open_preset", preset="scigrid_de")
    with pytest.raises(ActionError, match="no preset 'x'"):
        call("open_preset", preset="x")


def test_presets_are_complete() -> None:
    for id_, each in PRESETS.items():
        assert each.id == id_
        assert each.url.startswith("https://")
        assert each.source.startswith("https://")
        assert len(each.sha256) == 64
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
