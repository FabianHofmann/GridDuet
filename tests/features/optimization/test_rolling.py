"""The dispatch of one window after the other."""

from typing import Any

import pandas as pd
import pypsa
import pytest
import yaml

from gridduet.core import settings
from gridduet.core.example import build_example
from gridduet.core.grid import ActionError
from gridduet.core.runs import OUTCOMES, StepFailed
from gridduet.core.session import Session
from gridduet.features.optimization.rolling import count_windows
from gridduet.features.optimization.steps import optimize


def fixed(limit: float | None = None, is_cyclic: bool = False) -> pypsa.Network:
    """The example with a tank of a given size. Two fuels have emissions."""
    n = build_example()
    for c in n.components:
        for attr in [a for a in c.static if str(a).endswith("_nom_extendable")]:
            c.static[attr] = False
    n.stores["e_nom"], n.stores["e_initial"] = 4000.0, 100.0
    n.stores["e_cyclic"] = is_cyclic
    n.carriers["co2_emissions"] = 0.0
    n.carriers.loc[["gas", "lignite"], "co2_emissions"] = [0.2, 0.4]
    if limit is not None:
        n.add(
            "GlobalConstraint",
            "CO2",
            carrier_attribute="co2_emissions",
            sense="<=",
            constant=limit,
        )
    return n


def solve(n: pypsa.Network, **given: Any) -> pypsa.Network:
    settings.write(n, {**settings.DEFAULTS, **given})  # type: ignore[typeddict-item]
    optimize(n)
    return n


@pytest.mark.parametrize("is_cyclic", [False, True])
@pytest.mark.parametrize("limit", [1e9, 25_000])
def test_windows_come_close_to_all_at_once(limit: float, is_cyclic: bool) -> None:
    whole = solve(fixed(limit, is_cyclic))
    windows = {"horizon": 6, "overlap": 2}
    n = solve(fixed(limit, is_cyclic), rolling_horizon=windows)
    assert whole.objective * (1 - 1e-6) <= n.objective <= whole.objective * 1.005
    assert n.objective == pytest.approx(n.statistics.opex().sum())
    # Each window goes on where the one before has ended, and none empties the storage.
    given = fixed(limit, is_cyclic).stores
    columns = ["e_initial", "e_cyclic"]
    assert n.stores[columns].equals(given[columns])
    loads, made = n.loads_t.p.sum(axis=1), n.generators_t.p.sum(axis=1)
    assert len(loads.dropna()) == len(made.dropna()) == 24
    (used,), (usual,) = n.meta[OUTCOMES], whole.meta[OUTCOMES]
    assert used["used"] <= limit * (1 + 1e-6)
    assert used["used"] == pytest.approx(usual["used"], rel=0.005)
    assert used["binding"] == usual["binding"] == (limit == 25_000)


def test_the_energy_of_a_limit_is_that_of_pypsa() -> None:
    """Also with inflow, spill and efficiencies."""
    n = fixed(1e9)
    n.carriers.loc["battery", "co2_emissions"] = 1.0
    n.generators["efficiency"] = 0.5
    bus = n.loads.bus.iloc[0]
    n.add("Carrier", "hydro", co2_emissions=3.0)
    n.add(
        "StorageUnit",
        "lake",
        bus=bus,
        carrier="hydro",
        p_nom=50,
        max_hours=2,
        inflow=70.0,
        state_of_charge_initial=20,
    )
    n.add(
        "GlobalConstraint",
        "lake",
        type="operational_limit",
        carrier_attribute="hydro",
        sense="<=",
        constant=1e9,
    )
    whole = solve(n.copy())
    one_by_one = solve(n.copy(), rolling_horizon={"horizon": 12})
    assert one_by_one.storage_units_t.spill.sum().sum() > 0
    for a, b in zip(whole.meta[OUTCOMES], one_by_one.meta[OUTCOMES], strict=True):
        assert a["name"] == b["name"]
        assert a["used"] == pytest.approx(b["used"], rel=0.01)


def test_one_window_is_all_at_once(call: Any, session: Session) -> None:
    found = call("set_optimization_settings", rolling_horizon={"horizon": 24})
    assert found["windows"] == 1 and found["expandable"] > 0
    usual = build_example()
    optimize(usual)
    call("optimize")
    call.wait_for_run()
    assert session.solved is not None
    assert session.solved.objective == pytest.approx(usual.objective)


def test_capacities_have_to_be_fixed(call: Any, session: Session) -> None:
    call("set_optimization_settings", rolling_horizon={"horizon": 8})
    with pytest.raises(ActionError, match="still expand"):
        call("optimize")


def test_a_window_without_a_solution_is_named() -> None:
    n = fixed()
    n.loads_t.p_set.iloc[14] *= 1.8
    with pytest.raises(StepFailed, match="No solution"):
        solve(n.copy(), rolling_horizon={"horizon": 24})
    with pytest.raises(StepFailed, match=r"window 2 of 2, 2030-06-01T12:00:00 to"):
        solve(n, rolling_horizon={"horizon": 12})


def test_unmet_demand_helps_where_kept_capacities_are_too_small() -> None:
    n = fixed()
    n.generators["p_nom_extendable"] = True
    n.generators["p_nom_set"] = n.generators["p_nom"]
    n.loads_t.p_set.iloc[14] *= 1.8
    windows = {"horizon": 12, "overlap": 2}
    with pytest.raises(StepFailed, match="allow unmet demand"):
        solve(n.copy(), rolling_horizon=windows)
    for bus in n.loads.bus.unique():
        n.add("Generator", f"{bus} unmet", bus=bus, p_nom=1e5, marginal_cost=1e4)
    solve(n, rolling_horizon=windows)
    unmet = n.generators_t.p.filter(like="unmet").sum(axis=1)
    assert unmet.iloc[14] > 1
    assert unmet.drop(unmet.index[14]).abs().max() < 1e-3


def test_a_sum_over_time_is_refused() -> None:
    n = fixed()
    patch = """
    constraints:
      lignite_energy:
        dims: []
        expression: >-
          sum(generators_p * snapshot_weighting_generators,
          over=[generator, scenario, snapshot]) <= 1e9
    """
    n.optimize.overrides.register(yaml.safe_load(patch), name="energy")
    with pytest.raises(StepFailed, match="'lignite_energy' counts over the whole time"):
        solve(n.copy(), rolling_horizon={"horizon": 8})
    solve(n, grouped_hours={"mode": "hours", "hours": 3})


def test_windows_do_not_work_with_scenarios(call: Any, session: Session) -> None:
    call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    with pytest.raises(ActionError, match="does not work with scenarios"):
        call("set_optimization_settings", rolling_horizon={"horizon": 8})
    call("undo")
    call("set_optimization_settings", rolling_horizon={"horizon": 8})
    call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    problem = call("get_optimization_settings")["problem"]
    assert "does not work with scenarios" in problem


def test_part_of_the_windows_can_change(call: Any) -> None:
    def change(**given: Any) -> Any:
        found = call("set_optimization_settings", rolling_horizon=given)
        return found["settings"]["rolling_horizon"]

    assert change(horizon=8, overlap=2) == {"horizon": 8, "overlap": 2}
    assert call("get_optimization_settings")["windows"] == 4
    assert change(horizon=6) == {"horizon": 6, "overlap": 2}
    assert change(overlap=0) == {"horizon": 6}
    assert change(horizon=None) == {}
    for wrong in ({"horizon": 0}, {"horizon": 4, "overlap": 4}, {"overlap": 1}):
        with pytest.raises(ActionError):
            change(**wrong)


def test_a_large_network_in_two_stages(call: Any, session: Session) -> None:
    """Choose the capacities with few snapshots, then dispatch all of them."""
    keep = {"p_nom": "set", "s_nom": "set", "e_nom": "set"}
    groups = {"mode": "segments", "segments": 8}
    call(
        "set_workflow",
        stages=[
            {
                "name": "expansion",
                "options": {"grouped_hours": groups, "rolling_horizon": {}},
            },
            {
                "name": "dispatch",
                "handover": keep,
                "options": {
                    "grouped_hours": {"mode": "off"},
                    "rolling_horizon": {"horizon": 8, "overlap": 2},
                },
            },
            {"name": "check", "after": "expansion", "handover": keep},
            {
                "name": "flow",
                "run": "power_flow",
                "handover": {"p": "set"},
                "inputs": {"Generator": {"control": "PV"}},
            },
        ],
    )
    call("run_workflow", actor="agent", wait=45)
    call.wait_for_run()
    runs = session.document.runs
    assert list(runs) == ["expansion", "dispatch", "check", "flow"], session.run
    shown = {name: len(settings.optimized(n).snapshots) for name, n in runs.items()}
    assert shown == {"expansion": 8, "dispatch": 24, "check": 24, "flow": 24}
    sizes = [n.stores.e_nom_opt.sum() for n in runs.values()]
    assert sizes[0] == pytest.approx(sizes[1])
    best, found = runs["check"].objective, runs["dispatch"].objective
    assert best * (1 - 1e-6) <= found <= best * 1.01


def one_bus(hours: int = 24, **store: Any) -> pypsa.Network:
    """Coal is cheap, but only in the first half there is enough of it."""
    n = pypsa.Network(snapshots=pd.date_range("2030", periods=hours, freq="h"))
    n.add("Bus", "b")
    n.add("Load", "l", bus="b", p_set=100)
    half = hours // 2
    profile = [1.0] * half + [0.5] * (hours - half)
    n.add("Generator", "coal", bus="b", p_nom=100, marginal_cost=30, p_max_pu=profile)
    n.add("Generator", "gas", bus="b", p_nom=200, marginal_cost=80)
    n.add("Store", "s", bus="b", **{"e_nom": 300, "e_initial": 300, **store})
    return n


HALVES = {"horizon": 12, "overlap": 0}


@pytest.mark.parametrize("years", [1, 52])
def test_stored_energy_counts_for_what_it_saves(years: int) -> None:
    n = one_bus()
    n.snapshot_weightings.loc[:, ["objective", "generators"]] = years
    solve(n, rolling_horizon=HALVES)
    assert n.stores_t.e["s"].iloc[11] == pytest.approx(300)
    assert n.objective == pytest.approx(78_000 * years)


def test_a_cycle_with_losses_gets_no_energy_for_free() -> None:
    def new() -> pypsa.Network:
        n = one_bus(standing_loss=0.05, e_cyclic=True)
        n.generators_t.p_max_pu["coal"] = [1.0, 0.5, 1.6] * 8
        return n

    whole = solve(new())
    n = solve(new(), rolling_horizon={"horizon": 6, "overlap": 2})
    assert n.objective >= whole.objective * (1 - 1e-6)


def test_a_cycle_ends_as_it_started() -> None:
    """Also if what is short in the last window costs more than anything before."""
    n = one_bus(e_cyclic=True, e_nom=1000)
    n.add("Generator", "unmet", bus="b", p_nom=1000, marginal_cost=10_000)
    n.generators.loc["gas", "p_nom"] = 60
    n.loads_t.p_set["l"] = [100.0] * 23 + [130.0]
    whole = solve(n.copy())
    solve(n, rolling_horizon=HALVES)
    assert n.objective >= whole.objective * (1 - 1e-6)


@pytest.mark.parametrize("sense", [">=", "=="])
def test_windows_can_miss_their_part_of_a_limit(sense: str) -> None:
    n = one_bus()
    n.generators["carrier"] = ["coal", "gas"]
    n.add("Carrier", ["coal", "gas"], used=[1.0, 0.0])
    n.add(
        "GlobalConstraint",
        "much coal",
        carrier_attribute="used",
        sense=sense,
        constant=1790,
    )
    solve(n, rolling_horizon={"horizon": 5, "overlap": 1})
    assert n.generators_t.p["coal"].sum() >= 1790 - 1e-3


@pytest.mark.parametrize("most", [float("inf"), 1000])
def test_a_yearly_minimum_works_with_kept_capacities(most: float) -> None:
    n = one_bus()
    n.generators.loc["gas", "p_nom"] = 50
    n.generators["p_nom_max"] = most
    n.generators["p_nom_extendable"] = True
    n.generators["p_nom_set"] = n.generators["p_nom"]
    n.generators.loc["gas", "e_sum_min"] = 1100
    solve(n, rolling_horizon=HALVES)
    assert n.generators_t.p["gas"].sum() >= 1100 - 1e-3
    assert (n.generators["p_nom_max"] == most).all()


@pytest.mark.parametrize("horizon", [24, 30])
def test_one_window_needs_no_overlap(horizon: int) -> None:
    assert count_windows(24, horizon, 2) == 1
