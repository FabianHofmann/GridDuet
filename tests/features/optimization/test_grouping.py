"""Neighbouring snapshots that are optimized as one."""

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest

from gridduet.core import grouping, settings
from gridduet.core.example import build_example
from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.optimization.steps import optimize


def solve(n: pypsa.Network, **given: Any) -> pypsa.Network:
    settings.write(n, {**settings.DEFAULTS, **given})  # type: ignore[typeddict-item]
    optimize(n)
    return n


def hours(number: int) -> dict[str, Any]:
    return {"mode": "hours", "hours": number}


def segments(number: int) -> dict[str, Any]:
    return {"mode": "segments", "segments": number}


@pytest.mark.parametrize("groups", [hours(1), segments(24), segments(1000)])
def test_groups_of_one_change_nothing(groups: Any) -> None:
    usual, grouped = (
        solve(build_example()),
        solve(build_example(), grouped_hours=groups),
    )
    assert grouped.objective == pytest.approx(usual.objective)
    usual_prices = usual.buses_t.marginal_price
    pd.testing.assert_frame_equal(
        grouped.buses_t.marginal_price, usual_prices, check_freq=False
    )


@pytest.mark.parametrize("groups", [hours(3), segments(7)])
def test_the_views_show_what_was_optimized(groups: Any) -> None:
    n = build_example()
    settings.write(n, {**settings.DEFAULTS, "grouped_hours": groups})
    found = settings.groups(n)
    assert found is not None
    inputs = grouping.shrink(n, found)
    n.optimize(log_to_console=False)
    solved = {(c.name, k): v.copy() for c in n.components for k, v in c.dynamic.items()}
    capacity = n.stores.e_nom_opt.copy()
    grouping.expand(n, inputs, found)
    assert len(n.snapshots) == 24 and len(n.generators_t.p) == 24
    shown = settings.optimized(n)
    assert len(shown.snapshots) == len(found.first)
    for c in shown.components:
        for attr, series in c.dynamic.items():
            np.testing.assert_allclose(
                series.to_numpy(float),
                solved[c.name, attr].to_numpy(float),
                atol=1e-6,
                err_msg=f"{c.name} {attr}",
            )
    pd.testing.assert_series_equal(shown.stores.e_nom_opt, capacity)
    # All snapshots together have the same cost, and the inputs are those of before.
    assert n.statistics.opex().sum() == pytest.approx(shown.statistics.opex().sum())
    pd.testing.assert_frame_equal(n.loads_t.p_set, build_example().loads_t.p_set)
    level = n.stores_t.e
    assert (level <= n.stores.e_nom_opt + 1e-6).all().all()


def test_energy_counts_by_hours() -> None:
    n = build_example()
    n.snapshot_weightings.loc[n.snapshots[::2], :] = 3.0
    demand = n.loads_t.p_set.sum(axis=1) @ n.snapshot_weightings.generators
    shown = settings.optimized(solve(n, grouped_hours=hours(4)))
    weights = shown.snapshot_weightings.generators
    assert weights.tolist() == [8.0] * 6
    assert shown.loads_t.p.sum(axis=1) @ weights == pytest.approx(demand)


def test_segments_are_short_where_much_changes() -> None:
    steps = np.repeat([0.0, 1.0, 0.2, 0.9], [5, 1, 12, 6])[:, None]
    noise = 0.01 * np.sin(np.arange(24))[:, None]
    assert grouping.segment(steps + noise, 4).tolist() == [0, 5, 6, 18]


def test_segments_merge_the_closest_neighbours() -> None:
    values = np.random.default_rng(1).random((30, 4))
    groups = [[i] for i in range(30)]
    while len(groups) > 6:

        def growth(i: int, groups: list[list[int]] = groups) -> float:
            def spread(rows: list[int]) -> float:
                return float(((values[rows] - values[rows].mean(axis=0)) ** 2).sum())

            both = groups[i] + groups[i + 1]
            return spread(both) - spread(groups[i]) - spread(groups[i + 1])

        at = min(range(len(groups) - 1), key=growth)
        groups[at : at + 2] = [groups[at] + groups[at + 1]]
    assert grouping.segment(values, 6).tolist() == [rows[0] for rows in groups]


def test_a_gap_in_time_ends_a_block() -> None:
    days = pd.date_range("2030-01-01", periods=5, freq="h").append(
        pd.date_range("2030-06-01 01:00", periods=5, freq="h")
    )
    n = pypsa.Network(snapshots=days)
    groups = grouping.groups_of(n, None, hours=3)
    assert groups.sizes.tolist() == [3, 2, 2, 3]
    with pytest.raises(ActionError, match="into segments instead"):
        grouping.groups_of(pypsa.Network(snapshots=["a", "b"]), None, hours=3)


def test_what_is_counted_in_snapshots_fits_to_the_groups() -> None:
    n = build_example()
    name = n.generators.index[0]
    n.generators.loc[name, ["ramp_limit_up", "min_up_time"]] = [0.1, 7]
    groups = grouping.groups_of(n, None, hours=3)
    before = n.generators.copy()
    inputs = grouping.shrink(n, groups)
    np.testing.assert_allclose(n.generators_t.ramp_limit_up[name], 0.3)
    assert list(n.generators_t.ramp_limit_up) == [name]
    assert n.generators.min_up_time[name] == 3
    grouping.expand(n, inputs, groups)
    assert n.generators_t.ramp_limit_up.empty
    changed = ["ramp_limit_up", "min_up_time", "up_time_before"]
    pd.testing.assert_frame_equal(n.generators[changed], before[changed])


@pytest.mark.parametrize("groups", [hours(6), segments(4)])
def test_groups_in_scenarios_periods_and_a_part_of_the_time(
    call: Any, session: Session, groups: Any
) -> None:
    call("set_investment_periods", years=[2030, 2040])
    call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    found = call(
        "set_optimization_settings",
        grouped_hours=groups,
        snapshots={"first": "2030-06-01T12:00"},
    )
    each = 2 if groups["mode"] == "hours" else 4
    assert (found["optimized"], found["solved"]) == (24, 2 * each)
    call("optimize")
    call.wait_for_run()
    assert session.run and session.run.status == "solved", session.run
    assert session.results is not None and len(session.results.snapshots) == each
    hours_shown = session.results.snapshot_weightings.generators.sum()
    assert hours_shown == 12


def test_the_app_with_groups(call: Any, session: Session) -> None:
    session.preview = True
    call("set_optimization_settings", actor="agent", grouped_hours={"mode": "hours"})
    assert session.proposal
    (text,) = session.proposal.info()["parts"]
    assert text == "Grouped hours: blocks of 3 hours, instead of off"
    call("apply_proposal", version=session.proposal.state_id)
    call("optimize", actor="agent", wait=40)
    call.wait_for_run()
    assert call("get_state")["results"]["snapshots"]["count"] == 8
    assert call("explain_result", snapshot=6)["price"]["findings"]
    call("save_network", path="grouped.nc")
    call("load_network", path="grouped.nc")
    assert len(session.network.snapshots) == 24
    assert session.results is not None and len(session.results.snapshots) == 8
    # Without groups, the next results have all snapshots again.
    call("set_optimization_settings", grouped_hours={"mode": "off"})
    call("optimize")
    call.wait_for_run()
    assert len(session.results.snapshots) == 24


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ({"mode": "hours", "segments": 5}, "do not belong to hours"),
        ({"mode": "off", "hours": 5}, "do not belong to off"),
        ({"mode": "segments", "segments": 0}, "at least 1"),
    ],
)
def test_wrong_groups_are_refused(
    call: Any, session: Session, given: Any, message: str
) -> None:
    with pytest.raises(ActionError, match=message):
        call("set_optimization_settings", grouped_hours=given)
    stage = {"name": "a", "options": {"grouped_hours": given}}
    with pytest.raises(ActionError, match=message):
        call("set_workflow", stages=[stage])


def test_a_number_stays_if_the_mode_does(call: Any) -> None:
    def change(**given: Any) -> Any:
        found = call("set_optimization_settings", grouped_hours=given)
        return found["settings"]["grouped_hours"]

    assert change(mode="hours", hours=6) == change(mode="hours") == hours(6)
    assert change(mode="hours", hours=None) == hours(3)
    assert change(mode="segments") == segments(1500)


@pytest.mark.parametrize("kept", ["x", [], [12, 13], [0, 24], [-1, 25], [24.0]])
def test_a_file_with_wrong_groups_opens(call: Any, session: Session, kept: Any) -> None:
    n = solve(build_example())
    n.meta = {**n.meta, grouping.META: kept}
    n.export_to_netcdf(Path(session.workspace) / "odd.nc")
    call("load_network", path="odd.nc")
    assert call("get_state")["results"]["snapshots"]["count"] == 24


def test_a_given_level_counts_wherever_it_is_in_a_group() -> None:
    n = build_example()
    level = pd.Series(np.nan, n.snapshots)
    level.iloc[12] = 7.0
    store = n.stores.index[0]
    n.stores_t.e_set[store] = level
    grouping.shrink(n, grouping.groups_of(n, None, hours=3))
    assert n.stores_t.e_set[store].dropna().tolist() == [7.0]


def test_a_link_that_runs_both_ways_keeps_its_ramp_limit() -> None:
    n = pypsa.Network(snapshots=pd.date_range("2030", periods=6, freq="h"))
    n.add("Bus", ["a", "b"])
    n.add("Link", ["both", "one"], bus0="a", bus1="b", p_min_pu=[-1.0, 0.0])
    n.links["ramp_limit_up"] = 1.0
    grouping.shrink(n, grouping.groups_of(n, None, hours=1))
    assert n.links_t.ramp_limit_up.columns.tolist() == ["both"]
    assert (n.links_t.ramp_limit_up["both"] == 1).all()
