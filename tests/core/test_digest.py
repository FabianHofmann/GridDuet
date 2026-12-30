"""Whether two networks have the same inputs."""

from pathlib import Path
from typing import Any

import pypsa
import pytest

from gridduet.core import parts, registry
from gridduet.core.digest import digest
from gridduet.core.session import Session


@pytest.mark.parametrize("kind", ["plain", "scenarios", "periods"])
def test_a_file_does_not_change_it(session: Session, tmp_path: Path, kind: str) -> None:
    n = session.network
    if kind == "scenarios":
        n.set_scenarios({"a": 0.5, "b": 0.5})
    if kind == "periods":
        n.set_investment_periods([2030, 2040])
    # The file has a carrier for it, too.
    n.add("Bus", "somewhere", carrier="never added")
    before = digest(n)
    n.export_to_netcdf(tmp_path / "a.nc")
    again = parts.load(tmp_path / "a.nc")
    assert digest(again) == before
    again.c.generators.static["p_nom"] += 1
    assert digest(again) != before


def reloaded(n: pypsa.Network, path: Path) -> pypsa.Network:
    n.export_to_netcdf(path)
    return parts.load(path)


def test_a_series_that_never_changes(session: Session, tmp_path: Path) -> None:
    n = session.network
    name = n.c.generators.static.index[0]
    n.c.generators.dynamic["p_max_pu"][name] = 1.0
    before = digest(n)
    # The file has no series that is always at the default.
    assert digest(reloaded(n, tmp_path / "a.nc")) == before
    n.c.generators.dynamic["p_max_pu"].loc[n.snapshots[0], name] = 0.5
    varying = digest(n)
    assert varying != before
    assert digest(reloaded(n, tmp_path / "b.nc")) == varying


def test_what_only_limits_read(session: Session, tmp_path: Path) -> None:
    n = session.network
    carrier = n.c.carriers.static.index[0]
    limit = {"carrier_attribute": "so2", "sense": "<=", "constant": 5.0}
    n.add("GlobalConstraint", "SO2", **limit)
    n.c.carriers.static["so2"] = 0.0
    before = digest(n)
    n.c.carriers.static.loc[carrier, "so2"] = 2.0
    assert digest(n) != before
    assert digest(reloaded(n, tmp_path / "a.nc")) == digest(n)


def test_the_example_with_a_run(session: Session, call: Any, tmp_path: Path) -> None:
    before = digest(session.network)
    call("optimize")
    call.wait_for_run()
    call("save_network", path="a.nc")
    again = Session(session.workspace)
    registry.call(again, "load_network", {"path": "a.nc"}, "human")
    assert digest(again.network) == before == digest(session.network)
    storage = {"name": "Hamburg storage", "type": "hydrogen_storage"}
    call("edit_composite", **storage, values={"min_hours": 200})
    assert digest(session.network) != before


def test_a_series_without_values(session: Session, tmp_path: Path) -> None:
    n = session.network
    name = n.c.generators.static.index[0]
    n.c.generators.dynamic["p_set"][name] = float("nan")
    assert digest(reloaded(n, tmp_path / "a.nc")) == digest(n)
