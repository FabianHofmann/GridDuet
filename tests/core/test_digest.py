"""Whether two networks have the same inputs."""

from pathlib import Path

import pytest

from gridduet.core import parts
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
