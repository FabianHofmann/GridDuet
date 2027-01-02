import hashlib
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd
import pypsa
import pytest
from preset_site import Site

from gridduet.core import recipe
from gridduet.core.downloads import Remote
from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.data import tables
from gridduet.features.data.catalogue import DATASETS

DE = {"countries": ["DE"]}
PROFILES = {"onwind": "Hamburg wind", "solar": "Munich solar"}


def annuity(years: float, rate: float = 0.07) -> float:
    return rate / (1 - (1 + rate) ** -years)


@pytest.fixture
def n(session: Session, published: Path) -> pypsa.Network:
    return session.network


# Downloads ----------------------------------------------------------------------------


@pytest.fixture
def remote(cache: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The costs of two years, from a server of the test."""
    site = Site(b"technology,parameter\n" * 1000)
    checksum = hashlib.sha256(site.content).hexdigest()
    file = Remote(site.url, len(site.content), checksum)
    files = {"costs_2030.csv": file, "costs_2035.csv": file}
    monkeypatch.setitem(DATASETS, "costs", replace(DATASETS["costs"], files=files))
    yield site
    site.go_on.set()
    site.server.shutdown()


def is_downloaded(call: Any) -> bool:
    found = {each["id"]: each for each in call("list_datasets")}
    return bool(found["costs"]["is_downloaded"])


def test_download_once(call: Any, session: Session, remote: Site) -> None:
    before = session.state_id
    call("download_dataset", dataset="costs", actor="agent")
    state = call("get_state", wait=20, actor="agent")
    assert state["downloads"] == {}
    assert is_downloaded(call)
    assert [(e["summary"], e["actor"]) for e in state["log"]] == [
        ("Download 'Technology data of PyPSA'", "agent"),
        ("Downloaded 'Technology data of PyPSA'", "agent"),
    ]
    call("download_dataset", dataset="costs")
    assert len(remote.requests) == 2
    assert session.state_id == before

    call("discard_dataset", dataset="costs")
    assert not is_downloaded(call)


def test_cancel_a_download(call: Any, session: Session, remote: Site) -> None:
    remote.go_on.clear()
    call("download_dataset", dataset="costs")
    call("discard_dataset", dataset="costs")
    remote.go_on.set()
    assert session.downloads == {}
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and "follow" in thread.name:
            thread.join(20)
    assert not is_downloaded(call)


def test_refuse_another_file(call: Any, session: Session, remote: Site) -> None:
    remote.content = b"something else" * 1500
    call("download_dataset", dataset="costs")
    end = time.monotonic() + 20
    while session.downloads["data:costs"]["status"] != "failed":
        assert time.monotonic() < end
        time.sleep(0.02)
    assert "not the expected file" in str(session.downloads["data:costs"]["problem"])
    assert not is_downloaded(call)


def test_nothing_works_before_the_download(call: Any, cache: Path) -> None:
    with pytest.raises(ActionError, match="not downloaded yet"):
        call("prepare_network", costs={})
    with pytest.raises(ActionError, match="not downloaded yet"):
        call("read_dataset", dataset="demand")


def test_published_files_are_complete() -> None:
    for dataset in DATASETS.values():
        for remote in dataset.files.values():
            assert remote.url.startswith("https://")
            assert len(str(remote.sha256)) == 64


# Look at it ---------------------------------------------------------------------------


def test_read_rows(call: Any, published: Path) -> None:
    found = call("read_dataset", dataset="power_plants", country="Germany", limit=1)
    names = [column["name"] for column in found["columns"]]
    assert dict(zip(names, found["rows"][0], strict=True))["name"] == "Old nuclear"
    assert found["total"] == 12
    running = call("read_dataset", dataset="power_plants", country="DE", year=2025)
    assert running["total"] == 10
    coal = call("read_dataset", dataset="power_plants", search="coal")
    assert [row[0] for row in coal["rows"]] == [
        "Port coal",
        "Border coal",
        "Harbour coal",
    ]
    demand = call("read_dataset", dataset="demand", country="AT", year=2019)
    assert demand["rows"] == [["AT", 2019, pytest.approx(52.518), 6000, 7]]
    costs = call("read_dataset", dataset="costs", search="ccgt", limit=2, offset=3)
    assert costs["total"] == 4
    assert costs["rows"][0][:3] == ["CCGT", "lifetime", 25]
    with pytest.raises(ActionError, match="same for all countries"):
        call("read_dataset", dataset="costs", country="DE")


# Demand -------------------------------------------------------------------------------


def hour_of(date: str) -> float:
    """What Germany needs then, in the files of the test."""
    start = pd.Timestamp(date[:4])
    return 20000.0 + (pd.Timestamp(date) - start) / pd.Timedelta(hours=1)


def test_give_demand_to_the_loads(call: Any, session: Session, n: Any) -> None:
    before = n.loads_t.p_set.mean()
    answer = call("prepare_network", demand=DE)
    assert answer["created"] == {}
    assert answer["changed"] == 6
    after = session.network.loads_t.p_set
    total = after.sum(axis=1)
    assert total.iloc[0] == pytest.approx(hour_of("2019-06-01"), abs=0.01)
    # Short gaps and single errors are filled from the hours around them.
    assert total.iloc[3] == pytest.approx(hour_of("2019-06-01 03:00"), abs=0.01)
    assert total.iloc[6] == pytest.approx(hour_of("2019-06-01 06:00"), abs=0.01)
    shares = after.mean() / after.mean().sum()
    pd.testing.assert_series_equal(shares, before / before.sum(), atol=1e-5)
    # It is the same once more, not twice as much.
    call("prepare_network", demand=DE | {"scale": 2})
    again = session.network.loads_t.p_set.sum(axis=1)
    assert again.iloc[0] == pytest.approx(2 * total.iloc[0], rel=1e-5)


def test_new_loads_by_shares(call: Any, session: Session, n: Any) -> None:
    loads = [{"type": "Load", "name": name} for name in n.loads.index]
    call.confirm(call("delete_components", components=loads))
    with pytest.raises(ActionError, match="no load with a demand in DE"):
        call("prepare_network", demand=DE)
    shares = {"Berlin": 3, "Munich": 1, "Hamburg": 0}
    answer = call("prepare_network", demand=DE | {"split": "shares", "shares": shares})
    assert answer["created"] == {"Load": 2}
    means = session.network.loads_t.p_set.mean()
    assert means["Berlin demand"] == pytest.approx(3 * means["Munich demand"])
    answer = call("prepare_network", demand=DE | {"split": "equal"})
    assert (answer["created"], answer["removed"]) == ({"Load": 6}, 2)
    # Not at the bus inside of the hydrogen storage.
    assert "Hamburg storage h2 demand" not in session.network.loads.index
    with pytest.raises(ActionError, match="no fitting bus Paris"):
        wrong = {"split": "shares", "shares": {"Paris": 1}}
        call("prepare_network", demand=DE | wrong)


def test_other_loads_count_as_well(call: Any, n: Any) -> None:
    answer = call("prepare_network", demand=DE | {"split": "equal"})
    assert "other loads, which stay" in answer["notes"][0]


def test_long_gaps_are_refused(call: Any, session: Session, n: Any) -> None:
    before = session.state_id
    with pytest.raises(ActionError, match=r"no value for 7 snapshots.*2020"):
        call("prepare_network", demand={"countries": ["Austria"]})
    with pytest.raises(ActionError, match="no demand of DE in 2014"):
        call("prepare_network", demand=DE | {"year": 2014})
    with pytest.raises(ActionError, match="no country 'Atlantis'"):
        call("prepare_network", demand={"countries": ["Atlantis"]})
    assert session.state_id == before


def test_snapshots_of_several_hours(call: Any, session: Session, n: Any) -> None:
    n.set_snapshots(pd.date_range("2028-02-28", periods=16, freq="3h"))
    n.loads_t.p_set = pd.DataFrame(index=n.snapshots)
    n.loads["p_set"] = 1.0
    answer = call("prepare_network", demand=DE)
    total = session.network.loads_t.p_set.sum(axis=1)
    # The mean of three hours, and 2019 has no 29 February.
    first = hour_of("2019-02-28") + 1
    assert total.iloc[0] == pytest.approx(first, abs=0.01)
    assert total.iloc[8] == pytest.approx(first, abs=0.01)
    assert (
        "28 February 2028 is a Monday, but in 2019 it was a Thursday"
        in (answer["notes"][0])
    )


def test_each_period_has_the_demand(call: Any, session: Session, n: Any) -> None:
    call("set_investment_periods", years=[2030, 2040])
    call("prepare_network", demand=DE)
    total = session.network.loads_t.p_set.sum(axis=1)
    assert len(total) == 48
    assert total.loc[2030].tolist() == total.loc[2040].tolist()


def test_hours_of_a_leap_year() -> None:
    times = pd.DatetimeIndex(["2028-02-29 05:30", "2028-03-01", "2028-12-31 23:00"])
    assert tables.hour_positions(times, 2019).tolist() == [1397, 1416, 8759]
    assert tables.hour_positions(times, 2020).tolist() == [1421, 1440, 8783]


# Power plants -------------------------------------------------------------------------


def test_add_power_plants(call: Any, session: Session, n: Any) -> None:
    before = n.generators.index
    answer = call("prepare_network", power_plants=DE | {"profiles": PROFILES})
    network = session.network
    sizes = network.generators.p_nom.drop(before).to_dict()
    assert sizes == {
        "Hamburg coal": 1000,
        "Hamburg onwind": 300,
        "Munich CCGT": 500,
        "Munich OCGT": 20,
        "Munich solar 2": 100,
    }
    # The hours of the second one make no sense, so it has the usual 6.
    pump = network.stores.loc["Munich PHS"]
    assert pump.e_nom == pytest.approx(2000 + 600)
    assert pump.max_hours == pytest.approx(2600 / 350, abs=1e-3)
    profiles = network.generators_t.p_max_pu
    assert profiles["Hamburg onwind"].tolist() == profiles["Hamburg wind"].tolist()
    assert "coal" in network.carriers.index
    assert answer["megawatts"]["coal"] == 1000
    notes = " ".join(answer["notes"])
    assert "50 MW of hydro with a reservoir" in notes
    assert "other kinds: Heat Storage" in notes
    assert "Hamburg wind, Munich solar, Berlin lignite" in notes
    assert "Hamburg coal" not in notes
    assert "no costs yet" in notes


def test_plants_without_a_profile_are_left_out(call: Any, n: Any) -> None:
    answer = call("prepare_network", power_plants=DE | {"year": 2020})
    assert "onwind" not in answer["megawatts"]
    assert answer["megawatts"]["nuclear"] == 1400
    assert any("It can have the one of 'Hamburg wind'" in x for x in answer["notes"])
    with pytest.raises(ActionError, match="no `p_max_pu` over time"):
        wrong = {"profiles": {"solar": "Munich gas"}}
        call("prepare_network", power_plants=DE | wrong)
    with pytest.raises(ActionError, match="no technology wind"):
        call("prepare_network", power_plants=DE | {"technologies": ["wind"]})


def test_countries_of_the_buses(call: Any, session: Session, n: Any) -> None:
    germany = ["Hamburg", "Berlin", "Hannover", "Cologne", "Frankfurt"]
    labels = {"Austria": ["Munich"], "Germany": germany}
    call("edit_group", name="land", labels={label: {} for label in labels})
    for label, buses in labels.items():
        members = [{"type": "Bus", "name": bus} for bus in buses]
        call("assign_group", group="land", label=label, components=members)
    found = call("get_data_recipe")
    assert found["country_columns"] == [{"name": "land", "countries": ["AT", "DE"]}]
    with pytest.raises(ActionError, match="no column 'country'"):
        call("prepare_network", power_plants={})
    call("prepare_network", power_plants={"country_by": "land"})
    sizes = session.network.generators.p_nom
    assert sizes["Munich coal"] == 400
    # The nearest one in Germany, although Munich is nearer.
    assert sizes["Frankfurt CCGT"] == 500
    with pytest.raises(ActionError, match="No bus has the country FR"):
        call(
            "prepare_network", power_plants={"country_by": "land", "countries": ["FR"]}
        )


def test_each_scenario_keeps_its_profile(call: Any, session: Session, n: Any) -> None:
    call(
        "set_scenarios",
        weights={"calm": 0.5, "windy": 0.5},
    )
    call(
        "change_many",
        type="Generator",
        attribute="p_max_pu",
        change="multiply",
        value=0.5,
        names=["Hamburg wind"],
        scenario="calm",
    )
    options = {"power_plants": DE | {"profiles": PROFILES}, "demand": DE, "costs": {}}
    call("prepare_network", **options)
    profiles = session.network.generators_t.p_max_pu
    for scenario in ("calm", "windy"):
        new, old = (profiles[scenario, x] for x in ("Hamburg onwind", "Hamburg wind"))
        assert new.tolist() == old.tolist()
    assert profiles["calm", "Hamburg onwind"].iloc[0] == pytest.approx(0.4)
    assert call("get_data_recipe")["power_plants"]["created"] == 6


# Costs --------------------------------------------------------------------------------


def test_set_costs(call: Any, session: Session, n: Any) -> None:
    n.generators.loc["Frankfurt gas", "overnight_cost"] = 5.0
    tank = n.stores.loc["Hamburg storage tank"].copy()
    answer = call("prepare_network", costs={"technologies": {"gas": "CCGT"}})
    network = session.network
    gas = network.generators.loc["Frankfurt gas"]
    # The network has one day, and PyPSA wants the costs of that.
    day = 1 / 365
    assert gas.capital_cost == pytest.approx(1e6 * annuity(25) * day, abs=1e-3)
    assert pd.isna(gas.overnight_cost)
    assert gas.marginal_cost == 4 + 30 / 0.5
    assert gas.efficiency == 0.5
    assert network.carriers.co2_emissions["gas"] == 0.2
    battery = network.stores.loc["Munich battery"]
    each = 200 * annuity(10) / 4 + 100 * annuity(20)
    assert battery.capital_cost == pytest.approx(1000 * each * day, abs=1e-3)
    assert battery.efficiency_store == pytest.approx(0.9)
    # Parts of composites have the values of their parameters.
    assert network.stores.loc["Hamburg storage tank"].equals(tank)
    assert network.generators.marginal_cost["Hamburg wind"] == 0.5
    assert answer["notes"] == [
        "No costs for wind. Say what they are if they fit.",
        "The costs are in euros of 2025.",
        "The snapshots stand for 0.00274 years, so investment and fixed costs are for "
        "that time. Set the costs again if you change the snapshots or their weights.",
    ]
    session.network.snapshot_weightings.loc[:, :] = 365.0
    call("prepare_network", costs={"technologies": {"gas": "CCGT"}})
    gas = session.network.generators.loc["Frankfurt gas"]
    assert gas.capital_cost == pytest.approx(1e6 * annuity(25), abs=1e-3)
    with pytest.raises(ActionError, match="is a storage"):
        call("prepare_network", costs={"technologies": {"gas": "PHS"}})
    with pytest.raises(ActionError, match="has the carrier coal"):
        call("prepare_network", costs={"technologies": {"coal": "coal"}})


def test_leave_a_carrier_as_it_is(call: Any, session: Session, n: Any) -> None:
    call("prepare_network", costs={"technologies": {"battery": None, "gas": "CCGT"}})
    assert session.network.stores.capital_cost["Munich battery"] == 0
    saved = call("get_data_recipe")["costs"]["options"]
    assert saved["technologies"] == {"battery": None, "gas": "CCGT"}


# The recipe ---------------------------------------------------------------------------


def test_run_it_again(call: Any, session: Session, n: Any) -> None:
    before = set(n.generators.index)
    call("prepare_network", power_plants=DE | {"year": 2020}, costs={})
    assert session.network.generators.marginal_cost["Hamburg coal"] == 3 + 8 / 0.4
    assert "nuclear" in session.network.carriers.index
    answer = call("prepare_network", power_plants=DE | {"year": 2025})
    network = session.network
    assert answer["removed"] == 5
    assert "Hamburg nuclear" not in network.generators.index
    assert "nuclear" not in network.carriers.index
    assert "Hamburg coal 2" not in network.generators.index
    # The new ones get the costs without asking for them.
    assert network.generators.marginal_cost["Hamburg coal"] == 3 + 8 / 0.4
    assert not any("no costs yet" in note for note in answer["notes"])

    call("undo")
    assert "Hamburg nuclear" in session.network.generators.index
    assert call("get_data_recipe")["power_plants"]["options"]["year"] == 2020

    call("prepare_network", remove=["power_plants", "costs"])
    assert set(session.network.generators.index) == before
    assert "coal" not in session.network.carriers.index
    assert call("get_data_recipe")["power_plants"] is None
    with pytest.raises(ActionError, match="no recipe for the costs"):
        call("prepare_network", remove=["costs"])


def test_it_follows_new_names(call: Any, session: Session, n: Any) -> None:
    demand = DE | {"split": "shares", "shares": {"Berlin": 1}}
    plants = DE | {"profiles": PROFILES}
    call("prepare_network", demand=demand, power_plants=plants, costs={})
    new_names = [
        ("Generator", "Hamburg coal", "Port"),
        ("Generator", "Hamburg wind", "Breeze"),
        ("Bus", "Berlin", "Capital"),
        ("Carrier", "coal", "hard coal"),
    ]
    updates = [{"type": t, "name": a, "new_name": b} for t, a, b in new_names]
    call("update_components", components=updates)
    found = call("get_data_recipe")
    assert found["demand"]["options"]["shares"] == {"Capital": 1}
    assert found["power_plants"]["options"]["profiles"]["onwind"] == "Breeze"
    assert found["costs"]["options"]["technologies"] == {"hard coal": "coal"}
    call(
        "prepare_network",
        power_plants=found["power_plants"]["options"],
        demand=found["demand"]["options"],
    )
    assert "Port" not in session.network.generators.index
    assert "Hamburg coal" in session.network.generators.index


def test_the_file_keeps_it(call: Any, session: Session, n: Any) -> None:
    call("prepare_network", power_plants=DE, costs={})
    call("save_network", path="filled.nc")
    call("load_network", path="filled.nc")
    found = call("get_data_recipe")
    assert found["power_plants"]["source"]["version"] == "0.9.1"
    assert found["power_plants"]["created"] == 4
    sources = call("get_setup_summary")["sources"]
    assert [each["dataset"] for each in sources] == ["power_plants", "costs"]


@pytest.mark.parametrize(
    "broken", [None, "text", {"costs": 1}, {"costs": {"options": {"year": 1}}}]
)
def test_a_strange_file_has_no_recipe(n: Any, broken: Any) -> None:
    n.meta = {recipe.META: broken}
    assert recipe.read(n) == {}


def test_the_agent_proposes_it(call: Any, session: Session, n: Any) -> None:
    call("set_preview", on=True)
    call("prepare_network", power_plants=DE, costs={}, actor="agent")
    assert "Hamburg coal" not in session.network.generators.index
    proposal = session.proposal
    assert proposal is not None
    assert proposal.parts[0] == (
        "Published data: power plants of 2025 in DE, from Power plants of "
        "powerplantmatching 0.9.1"
    )
    # An edit of the human repeats it on the new network.
    edit = {"type": "Generator", "name": "Munich gas", "values": {"p_nom": 1.0}}
    call("update_components", components=[edit])
    assert session.proposal is not None
    assert session.proposal.dropped == []
    assert "Hamburg coal" in session.proposal.network.generators.index


def test_removing_needs_the_human(call: Any, session: Session, n: Any) -> None:
    call("set_preview", on=False)
    call("prepare_network", power_plants=DE, actor="agent")
    asked = call("prepare_network", remove=["power_plants"], actor="agent")
    assert "power plants has created" in asked["reason"]
    assert "Hamburg coal" in session.network.generators.index
    call.confirm(asked)
    assert "Hamburg coal" not in session.network.generators.index


def test_running_again_needs_the_human_as_well(call: Any, n: Any) -> None:
    call("set_preview", on=False)
    first = call("prepare_network", power_plants=DE, actor="agent")
    assert first["created"]
    again = call("prepare_network", power_plants=DE | {"year": 2020}, actor="agent")
    assert "to make room for the new ones" in again["reason"]


def test_own_costs_stay_when_only_the_plants_run(
    call: Any, session: Session, n: Any
) -> None:
    call("prepare_network", power_plants=DE, costs={"technologies": {"gas": "CCGT"}})
    own = {"type": "Generator", "name": "Munich gas", "values": {"marginal_cost": 123}}
    call("update_components", components=[own])
    call("prepare_network", power_plants=DE | {"year": 2020})
    costs = session.network.generators.marginal_cost
    assert costs["Munich gas"] == 123
    assert costs["Hamburg coal"] == 23


def test_a_file_cannot_say_what_to_delete(call: Any, session: Session, n: Any) -> None:
    call("prepare_network", demand=DE, power_plants=DE)
    meta = recipe.read(session.network)
    meta["demand"]["created"] = {"Line": list(n.lines.index), "Bus": ["Hannover"]}
    meta["power_plants"]["created"]["Store"] = ["Hamburg storage tank"]
    # As from a later version. What it has created is still known.
    meta["power_plants"]["options"]["new"] = 1
    recipe.write(session.network, meta)
    call("prepare_network", demand=DE, power_plants=DE)
    network = session.network
    assert len(network.lines) == 8
    assert "Hannover" in network.buses.index
    assert "Hamburg storage tank" in network.stores.index
    assert "Hamburg coal 2" not in network.generators.index


def test_something_new_with_an_old_name_stays(
    call: Any, session: Session, n: Any
) -> None:
    call("prepare_network", power_plants=DE)
    ref = {"type": "Generator", "name": "Hamburg coal"}
    call.confirm(call("delete_components", components=[ref]))
    call("create_components", components=[ref | {"values": {"bus": "Hamburg"}}])
    call("prepare_network", remove=["power_plants"])
    assert "Hamburg coal" in session.network.generators.index


def test_new_plants_do_not_offer_their_profile(call: Any, n: Any) -> None:
    call("prepare_network", power_plants=DE | {"profiles": PROFILES})
    assert call("get_data_recipe")["profiles"]["onwind"] == ["Hamburg wind"]


def test_scenarios_keep_their_differences(call: Any, session: Session, n: Any) -> None:
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    loads = list(n.loads.index.unique("name"))
    call(
        "change_many",
        type="Load",
        attribute="p_set",
        change="multiply",
        value=3,
        names=loads,
        scenario="high",
    )
    answer = call("prepare_network", demand=DE)
    total = session.network.loads_t.p_set.iloc[0].groupby(level="scenario").sum()
    assert total["high"] == pytest.approx(3 * total["low"])
    assert total.mean() == pytest.approx(hour_of("2019-06-01"), abs=0.01)
    assert any("still differ" in note for note in answer["notes"])


def test_single_hours_are_no_means(call: Any, session: Session, n: Any) -> None:
    n.set_snapshots(pd.DatetimeIndex(["2019-01-15 18:00", "2019-07-15 18:00"]))
    n.loads_t.p_set = pd.DataFrame(index=n.snapshots)
    n.loads["p_set"] = 1.0
    call("prepare_network", demand=DE)
    total = session.network.loads_t.p_set.sum(axis=1)
    assert total.iloc[0] == pytest.approx(hour_of("2019-01-15 18:00"), abs=0.01)


def test_odd_components_get_no_costs(call: Any, session: Session, n: Any) -> None:
    n.add("Generator", "odd", bus="Berlin", carrier="battery")
    n.stores.loc["Munich battery", "max_hours"] = 0.0
    call("set_currency", currency="USD")
    gas = {"gas": "CCGT"}
    notes = call("prepare_network", costs={"technologies": gas})["notes"]
    assert any("No costs for odd, Munich battery" in note for note in notes)
    assert "But this network has its costs in USD." in notes
    assert session.network.carriers.co2_emissions["gas"] == 0.2
    call("prepare_network", costs={"technologies": {"gas": "solar"}})
    assert session.network.carriers.co2_emissions["gas"] == 0


@pytest.mark.parametrize("hours", [24, 48, 168])
def test_whole_days_have_their_mean(
    call: Any, session: Session, n: Any, hours: int
) -> None:
    n.set_snapshots(pd.date_range("2019-01-01", periods=5, freq=f"{hours}h"))
    n.snapshot_weightings.loc[:, :] = hours
    n.loads_t.p_set = pd.DataFrame(index=n.snapshots)
    n.loads["p_set"] = 1.0
    call("prepare_network", demand=DE)
    total = session.network.loads_t.p_set.sum(axis=1)
    assert total.iloc[1] == pytest.approx(20000 + hours + (hours - 1) / 2, abs=0.01)


def test_new_plants_on_an_old_carrier_have_emissions(
    call: Any, session: Session, n: Any
) -> None:
    n.add("Carrier", "coal")
    call("prepare_network", costs={"technologies": {"gas": "CCGT"}})
    call("prepare_network", power_plants=DE)
    assert session.network.carriers.co2_emissions["coal"] == 0.34


def test_options_of_another_version(call: Any, session: Session, n: Any) -> None:
    call("prepare_network", costs={"year": 2050, "technologies": {"gas": "CCGT"}})
    meta = recipe.read(session.network)
    meta["costs"]["options"]["new"] = 1
    recipe.write(session.network, meta)
    assert recipe.read(session.network)["costs"]["options"]["year"] == 2050
    meta["costs"]["options"] = {}
    recipe.write(session.network, meta)
    assert recipe.read(session.network)["costs"]["options"]["year"] == 2030
    with pytest.raises(ActionError, match="no recipe for the demand"):
        call("prepare_network", remove=["demand"], actor="agent")
