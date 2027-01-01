"""Demand, wind and sun before and after the hours are grouped."""

from typing import Any

import numpy as np
import pandas as pd
import pypsa
import pytest

from gridduet.core import settings
from gridduet.core.example import build_example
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
