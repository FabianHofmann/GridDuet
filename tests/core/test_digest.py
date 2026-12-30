"""Whether two networks have the same inputs."""

from pathlib import Path
from typing import Any

import pandas as pd
import pypsa
import pytest

from gridduet.core import parts, registry
from gridduet.core.digest import as_bytes, digest
from gridduet.core.session import Session


@pytest.mark.parametrize("kind", ["plain", "scenarios", "periods"])
def test_a_file_does_not_change_it(session: Session, tmp_path: Path, kind: str) -> None:
    n = session.network
    if kind == "scenarios":
        # A file can have them in another order.
        n.set_scenarios({"low": 0.4, "high": 0.6})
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


def test_a_series_without_values_counts_instead_of_the_constant(
    session: Session,
) -> None:
    n = session.network
    name = n.c.generators.static.index[0]
    n.c.generators.static.loc[name, "p_set"] = 100.0
    before = digest(n)
    n.c.generators.dynamic["p_set"][name] = float("nan")
    assert digest(n) != before


def test_what_a_run_writes_into_the_inputs(session: Session, tmp_path: Path) -> None:
    n = session.network
    line = n.c.lines.static.index[0]
    n.c.lines.static.loc[line, "type"] = "Al/St 240/40 4-bundle 380.0"
    n.c.lines.static.loc[line, "carrier"] = ""
    ends = {"bus0": n.c.lines.static.bus0[line], "bus1": n.c.lines.static.bus1[line]}
    n.add("Transformer", "t", **ends, type="160 MVA 380/110 kV")
    before = digest(n)
    solved = n.copy()
    solved.determine_network_topology()
    solved.calculate_dependent_values()
    for sub_network in solved.sub_networks.obj:
        sub_network.find_bus_controls()
    assert (solved.c.generators.static.control == "Slack").any()
    assert digest(solved) == before
    assert digest(reloaded(solved, tmp_path / "a.nc")) == before
    # But this is what a person sets for the power flow.
    n.c.generators.static["control"] = "PV"
    assert digest(n) != before


def test_yes_and_no() -> None:
    # A column of which most components have neither, before and after a file.
    before = pd.Series(["", True, False], dtype=object)
    after = pd.Series([float("nan"), 1.0, 0.0])
    assert as_bytes(before) == as_bytes(after)
    assert as_bytes(before) != as_bytes(pd.Series(["", True, True], dtype=object))
