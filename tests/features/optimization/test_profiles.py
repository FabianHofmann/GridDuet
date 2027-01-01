"""Demand, wind and sun before and after the hours are grouped."""

from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest

from gridduet.core import settings
from gridduet.core.example import build_example
from gridduet.core.registry import ACTIONS
from gridduet.features.optimization.profiles import read_profiles


def grouped(n: pypsa.Network, **given: Any) -> pypsa.Network:
    settings.write(n, {**settings.DEFAULTS, **given})  # type: ignore[typeddict-item]
    return n


def year() -> pypsa.Network:
    """Most is needed on the 1st of March at noon, and by far less heat."""
    times = pd.date_range("2030", periods=8760, freq="h")
    n = pypsa.Network(snapshots=times)
    n.add("Bus", ["a", "b"], carrier=["AC", "heat"])
    demand = pd.Series(50.0, times)
    demand["2030-03-01T12:00"] = 100.0
    n.add("Load", "power", bus="a", p_set=demand)
    n.add("Load", "warmth", bus="b", p_set=10)
    sun = np.clip(np.sin((times.hour - 6) / 12 * np.pi), 0, None)
    n.add("Generator", "pv", bus="a", carrier="solar", p_max_pu=sun)
    return n


def test_all_of_a_day_is_shown(call: Any) -> None:
    assert "profiles" not in call("get_optimization_settings")
    found = call("get_optimization_settings", profiles=True)["profiles"]
    assert [p["name"] for p in found["profiles"]] == ["Demand", "Wind", "Sun"]
    assert len(found["snapshots"]) == 24 and not found["is_part"]
    for profile in found["profiles"]:
        assert profile["after"] is None and max(profile["before"]) == 100


def test_groups_have_the_mean_of_their_hours(call: Any) -> None:
    call("set_optimization_settings", grouped_hours={"mode": "hours", "hours": 3})
    found = call("get_optimization_settings", profiles=True)["profiles"]
    assert found["mean_hours"] == 3
    for profile in found["profiles"]:
        means = np.reshape(profile["before"], (8, 3)).mean(axis=1)
        assert np.allclose(profile["after"], np.repeat(means, 3), atol=0.01)
        assert profile["ends_after"]["highest"] == pytest.approx(means.max(), abs=0.01)


def test_a_year_shows_the_week_of_the_highest_demand() -> None:
    found = read_profiles(grouped(year(), grouped_hours={"mode": "hours", "hours": 24}))
    assert len(found["snapshots"]) == 168 and found["is_part"]
    assert "2030-03-01T12:00:00" in found["snapshots"]
    demand, sun = found["profiles"]
    assert demand["name"] == "Demand of AC"
    assert demand["ends_before"] == {"lowest": 50, "highest": 100}
    assert demand["ends_after"] is not None and sun["ends_after"] is not None
    # A day on average has no night any more.
    assert demand["ends_after"]["highest"] < 53
    assert sun["ends_before"]["lowest"] == 0 and sun["ends_after"]["lowest"] > 30


def test_only_the_chosen_snapshots_count() -> None:
    chosen = {"first": "2030-06-01", "last": "2030-06-02"}
    found = read_profiles(grouped(year(), snapshots=chosen))
    assert len(found["snapshots"]) == 48
    assert found["profiles"][0]["ends_before"] == {"lowest": 100, "highest": 100}


@pytest.mark.parametrize("parts", ["periods", "scenarios", "numbers", "empty"])
def test_it_works_with_any_network(parts: str) -> None:
    n = build_example()
    if parts == "periods":
        n.set_investment_periods([2030, 2040])
    elif parts == "scenarios":
        n.set_scenarios({"low": 0.5, "high": 0.5})
    elif parts == "numbers":
        n = pypsa.Network(snapshots=range(500))
        n.add("Bus", "a")
        n.add("Load", "l", bus="a", p_set=np.arange(500.0))
    else:
        n = pypsa.Network()
    mode = {"mode": "segments", "segments": 4}
    found = read_profiles(grouped(n, grouped_hours=mode))
    sizes = {"periods": 24, "scenarios": 24, "numbers": 168, "empty": 1}
    assert len(found["snapshots"]) == sizes[parts]
    assert all(p["after"] is not None for p in found["profiles"])
    assert bool(found["profiles"]) == (parts != "empty")


@pytest.mark.parametrize("step", ["h", "MS", "6h"])
@pytest.mark.parametrize("at", [0, 6, -1])
def test_the_highest_demand_is_always_shown(step: str, at: int) -> None:
    n = pypsa.Network(snapshots=pd.date_range("2030", periods=400, freq=step))
    n.add("Bus", "a")
    demand = pd.Series(20.0, n.snapshots)
    demand.iloc[at] = 100
    n.add("Load", "l", bus="a", p_set=demand)
    found = read_profiles(n)
    (profile,) = found["profiles"]
    assert 100 in profile["before"]
    assert len(found["snapshots"]) == {"h": 168, "MS": 24, "6h": 28}[step]


def test_gaps_are_left_out_as_in_a_run() -> None:
    n = pypsa.Network(snapshots=pd.date_range("2030", periods=6, freq="h"))
    n.add("Bus", "a")
    n.add(
        "Load",
        "l",
        bus="a",
        p_set=pd.Series([100, 50, 30, 20, np.nan, 40.0], n.snapshots),
    )
    wind = pd.Series([0.5, 0.1, np.nan, np.nan, np.nan, np.nan], n.snapshots)
    n.add("Generator", "w", bus="a", carrier="wind", p_max_pu=wind)
    plain = read_profiles(n)["profiles"]
    assert plain[0]["before"] == [100, 50, 30, 20, None, 40]
    assert plain[1]["ends_before"] == {"lowest": 20, "highest": 100}
    demand, air = read_profiles(
        grouped(n, grouped_hours={"mode": "hours", "hours": 3})
    )["profiles"]
    assert demand["after"] == [60, 60, 60, 30, 30, 30]
    assert air["after"] == [60, 60, 60, None, None, None]


def test_what_is_inactive_does_not_count() -> None:
    n = year()
    n.add("Generator", "off", bus="a", carrier="solar", active=False)
    n.generators_t.p_max_pu["off"] = 1.0
    assert read_profiles(n)["profiles"][1]["ends_before"]["lowest"] == 0


def test_the_agent_gets_only_the_ends(call: Any, session: Any) -> None:
    answer = call("get_optimization_settings", profiles=True)
    told = ACTIONS["get_optimization_settings"].tell(session, answer)  # type: ignore[misc]
    assert told["profiles"]["mean_hours"] == 1
    assert told["profiles"]["in_percent"]["Sun"]["before"]["highest"] == 100
    assert "snapshots" not in told["profiles"]


def test_each_page_resets_only_its_own(call: Any, session: Any) -> None:
    # A window that does not fit any more must not hold back the others.
    window = {"first": "2040-01-01T00:00:00"}
    losses = {"mode": "secants"}
    grouped(session.network, snapshots=window, transmission_losses=losses)
    call("set_optimization_settings", reset="others")
    assert settings.changed(session.network) == {"snapshots": window}
    assert session.undo_steps[-1].summary == "Reset the optimization settings"
    grouped(session.network, snapshots=window, transmission_losses=losses)
    call("set_optimization_settings", reset="time")
    assert settings.changed(session.network) == {"transmission_losses": losses}
    assert session.undo_steps[-1].summary == "Reset the time axis"


@pytest.mark.parametrize("highest", [-50.0, 0.0])
def test_what_is_never_positive_is_left_out(highest: float) -> None:
    n = year()
    n.loads_t.p_set.loc["2030-06-01", "power"] = -50.0
    n.loads_t.p_set.loc["2030-06-01 12:00", "power"] = highest
    grouped(n, snapshots={"first": "2030-06-01", "last": "2030-06-01"})
    assert [p["name"] for p in read_profiles(n)["profiles"]] == ["Sun"]
