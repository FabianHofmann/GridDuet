from pathlib import Path
from typing import Any

import pandas as pd
import pypsa
import pytest

from gridduet.core import groups
from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.features.results import carriers, choices
from gridduet.features.results.facts import facts as facts_of
from gridduet.features.results.inputs import InputFacts

NORTH = [{"type": "Bus", "name": name} for name in ("Hamburg", "Hannover")]


def test_one_group_comes_without_the_long_composite_types(call: Any) -> None:
    assert not call("get_groups", group="carrier")["composite_types"]
    for all_types in ({}, {"group": "composite_type"}):
        assert call("get_groups", **all_types)["composite_types"]


def group(call: Any, name: str) -> dict[str, Any]:
    (found,) = call("get_groups", group=name)["groups"]
    return {label["name"]: label for label in found["labels"]}


def test_carriers_and_buses_are_groups(call: Any, session: Session) -> None:
    assert group(call, "carrier")["lignite"]["members"] == 2
    assert group(call, "bus")["Munich"]["members"] == 7
    call("select", groups=[{"group": "carrier", "label": "lignite"}])
    assert [ref["name"] for ref in session.selection] == [
        "Berlin lignite",
        "Cologne lignite",
    ]
    state = call("get_state")
    lignite = {"group": "carrier", "label": "lignite"}
    assert state["selected_groups"] == [lignite]
    assert state["selected_components"] == []
    call("select", groups=[{"group": "carrier", "label": "solar"}], mode="add")
    assert len(session.selection) == 3
    solar = {"group": "carrier", "label": "solar"}
    assert call("get_state")["selected_groups"] == [lignite, solar]
    with pytest.raises(ActionError, match="no label"):
        call("select", groups=[{"group": "carrier", "label": "coal"}])


@pytest.fixture
def two_carriers(session: Session) -> None:
    n = session.network
    n.add("Carrier", ["H2", "unused", "electrolysis", "DC"])
    n.add("Bus", "Kiel H2", carrier="H2", unit="kg")
    n.add("Link", "plant", bus0="Hamburg", bus1="Kiel H2", carrier="electrolysis")
    n.add("Link", "cable", bus0="Hamburg", bus1="Munich", carrier="AC")
    n.add("Load", "trucks", bus="Kiel H2", carrier="AC")


def names(refs: list[Any]) -> set[str]:
    return {ref["name"] for ref in refs}


@pytest.mark.usefixtures("two_carriers")
def test_energy_carriers_and_technologies_differ(call: Any, session: Session) -> None:
    energy = group(call, "bus_carrier")
    assert list(energy) == ["AC", "hydrogen", "H2"]
    assert energy["H2"]["unit"] == "kg"
    assert "unit" not in energy["AC"]
    technologies = group(call, "carrier")
    assert technologies["electrolysis"]["members"] == 1
    assert technologies["unused"]["members"] == 0
    assert "H2" not in technologies
    # Neither the buses nor the lines, which only repeat the carrier of their bus.
    assert technologies["AC"]["members"] == 2

    # What connects two energy carriers belongs to both.
    call("select", groups=[{"group": "bus_carrier", "label": "H2"}])
    assert names(session.selection) == {"Kiel H2", "plant", "trucks"}
    call("select", groups=[{"group": "bus_carrier", "label": "AC"}])
    assert {"plant", "Hamburg", "Hamburg wind"} <= names(session.selection)
    assert "trucks" not in names(session.selection)
    with pytest.raises(ActionError, match="attribute `carrier`"):
        call("assign_group", group="bus_carrier", label="H2", components=NORTH)


@pytest.mark.usefixtures("two_carriers")
def test_groups_form_a_tree(call: Any) -> None:
    def inside(group: str, label: str) -> tuple[set[str], set[str]]:
        found = call("get_groups", group=group, label=label)["inside"]
        return names(found["labels"]), names(found["components"])

    assert inside("bus_carrier", "H2") == ({"Kiel H2"}, set())
    assert inside("bus", "Kiel H2") == (set(), {"plant", "trucks"})
    assert inside("carrier", "wind") == (set(), {"Hamburg wind"})

    call("edit_group", name="zone", labels={"north": {}, "south": {}})
    countries = {"DE": {"zone": "north", "color": "#112233"}, "FR": {"zone": "south"}}
    call("edit_group", name="country", labels=countries)
    call("assign_group", group="country", label="DE", components=NORTH)
    assert inside("zone", "north") == ({"DE"}, set())
    load = [{"type": "Load", "name": "Berlin load"}]
    call("assign_group", group="country", label="DE", components=load)
    assert inside("country", "DE") == ({"Hamburg", "Hannover"}, {"Berlin load"})
    found = call("get_groups", group="zone", label="south")["inside"]
    assert found["labels"] == [
        {
            "group": "country",
            "name": "FR",
            "members": 0,
            "has_inside": False,
            "color": "",
        }
    ]
    # An empty label opens too, if another one is in it.
    assert group(call, "zone")["south"]["has_inside"]
    found = call("get_groups", group="bus_carrier", label="AC", limit=2)["inside"]
    assert (len(found["labels"]), found["total_labels"]) == (2, 6)
    with pytest.raises(ActionError, match="no label"):
        inside("zone", "west")
    with pytest.raises(ActionError, match="Give the group"):
        call("get_groups", label="north")


def test_buses_keep_the_label_of_their_country(call: Any, session: Session) -> None:
    call("edit_group", name="zone", labels={"north": {}, "south": {}})
    call("edit_group", name="country", labels={"DE": {"zone": "north"}})
    call("assign_group", group="country", label="DE", components=NORTH)
    before = group(call, "zone")["north"]["members"]
    munich = [{"type": "Bus", "name": "Munich"}]
    call("assign_group", group="zone", label="south", components=munich)
    zones = group(call, "zone")
    assert zones["north"]["members"] == before
    assert zones["south"]["members"] > 0
    # They follow their country when it moves.
    call("edit_group", name="country", labels={"DE": {"zone": "south"}})
    assert group(call, "zone")["north"]["members"] == 0
    assert set(session.network.buses.zone[["Hamburg", "Munich"]]) == {"south"}


def test_groups_in_a_cycle_can_be_repaired(call: Any) -> None:
    call("edit_group", name="zone", labels={"Z": {}})
    call("edit_group", name="country", labels={"DE": {"zone": "Z"}})
    call("assign_group", group="country", label="DE", components=NORTH)
    call("edit_group", name="zone", labels={"Z": {"country": "DE"}})
    found = {g["name"]: g for g in call("get_groups")["groups"]}
    assert "cycle" in found["zone"]["problem"]
    assert found["carrier"]["problem"] is None
    load = {"type": "Load", "name": "new", "values": {"bus": "Munich"}}
    call("create_components", components=[load])
    call("edit_group", name="zone", labels={"Z": {"country": ""}})
    assert group(call, "zone")["Z"]["members"] > 0


def test_technologies_without_a_carrier_or_a_table(call: Any, session: Session) -> None:
    n = session.network
    n.add("ShuntImpedance", "shunt", bus="Berlin")
    n.add("Generator", "odd", bus="Berlin", carrier="foo")
    found = group(call, "carrier")
    assert "AC" not in found
    assert found["foo"]["members"] == 1


def test_a_bus_carrier_without_a_carrier(call: Any, session: Session) -> None:
    session.network.add("Bus", "b", carrier="steam")
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    assert list(group(call, "bus_carrier")) == ["AC", "hydrogen", "steam"]
    call("select", groups=[{"group": "bus_carrier", "label": "steam"}])
    assert names(session.selection) == {"b"}


def test_components_follow_their_bus(call: Any, session: Session) -> None:
    call("edit_group", name="region", labels={"north": {"tso": "A"}, "south": {}})
    call("assign_group", group="region", label="north", components=NORTH)
    call("select", groups=[{"group": "region", "label": "north"}])
    chosen = {ref["name"] for ref in session.selection}
    # Both ends of this line are in the north, but not those of the others.
    assert {"Hamburg", "Hamburg wind", "Hannover load", "Hamburg-Hannover"} <= chosen
    assert "Hamburg-Berlin" not in chosen
    assert group(call, "region")["north"]["values"] == {"tso": "A"}

    wind = {"type": "Generator", "name": "Hamburg wind"}
    call("assign_group", group="region", label="south", components=[wind])
    assert group(call, "region")["south"]["members"] == 1
    # The other generators stay with their bus.
    assert group(call, "region")["north"]["members"] == 5
    call("assign_group", group="region", components=[wind])
    assert group(call, "region")["south"]["members"] == 0
    sums = session.network.statistics.installed_capacity(groupby="region")
    assert sums.sum() > 0


def test_labels_change(call: Any, session: Session) -> None:
    call("edit_group", name="region", labels={"north": {"goal": 5}, "south": {}})
    call("assign_group", group="region", label="north", components=NORTH)
    call("edit_group", name="region", rename={"north": "coast"}, remove=["south"])
    call("edit_group", name="region", labels={"coast": {"color": "#112233"}, "x": {}})
    labels = group(call, "region")
    assert labels["coast"]["values"] == {"goal": 5.0, "color": "#112233"}
    assert labels["coast"]["members"] >= 5
    assert list(labels) == ["coast", "x"]
    call("edit_group", name="region", remove=["coast"])
    assert set(session.network.buses.region) == {""}
    call("undo")
    assert group(call, "region")["coast"]["members"] >= 5
    call("remove_group", name="region")
    names = [each["name"] for each in call("get_groups")["groups"]]
    assert names == ["bus_carrier", "bus", "carrier", "composite_type"]


def test_a_column_becomes_a_group(call: Any, session: Session) -> None:
    session.network.buses["country"] = ["DE", "DE", "FR", "FR", "FR", "", ""]
    column = {"name": "country", "types": ["Bus"], "labels": 2}
    assert call("get_groups")["possible"] == [column]
    call("edit_group", name="country")
    assert list(group(call, "country")) == ["DE", "FR"]
    assert call("get_groups")["possible"] == []


def test_a_group_with_keys(call: Any) -> None:
    call("edit_group", name="region", labels={"north": {}})
    call("assign_group", group="region", label="north", components=NORTH)
    rows = {"0": {"region": "north", "carrier": "wind", "max": 9}}
    call("edit_group", name="target", keys=["region", "carrier"], labels=rows)
    assert group(call, "target")["0"] == {
        "name": "0",
        "values": {"region": "north", "carrier": "wind", "max": 9.0},
        "members": 1,
        "has_inside": True,
    }


@pytest.mark.parametrize("name", ["bus", "carrier", "generators", "Two words", "p_nom"])
def test_names_that_do_not_work(call: Any, name: str) -> None:
    with pytest.raises(ActionError):
        call("edit_group", name=name, labels={"a": {}})


def test_groups_with_scenarios(call: Any, session: Session) -> None:
    call("edit_group", name="region", labels={"north": {}})
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    call("assign_group", group="region", label="north", components=NORTH)
    call("edit_group", name="region", labels={"south": {"goal": 1}})
    assert group(call, "region")["north"]["members"] >= 5
    call("select", groups=[{"group": "region", "label": "north"}])
    assert len(session.selection) == len({r["name"] for r in session.selection})


def test_the_human_sees_proposed_groups(call: Any, session: Session) -> None:
    session.preview = True
    call("edit_group", actor="agent", name="region", labels={"north": {}})
    arguments = {"group": "region", "label": "north", "components": NORTH}
    call("assign_group", actor="agent", **arguments)
    assert session.proposal
    assert session.proposal.info()["parts"] == [
        "New group region with 1 label",
        "2 components in another region",
    ]
    assert len(session.network.groups) == 3


def test_groups_are_saved(call: Any, session: Session, tmp_path: Path) -> None:
    call("edit_group", name="region", labels={"north": {"goal": 1}})
    call("assign_group", group="region", label="north", components=NORTH)
    call("save_network", path="mine.nc")
    n = pypsa.Network(session.workspace / "mine.nc")
    assert n.groups.region.static.goal["north"] == 1


def test_time_series_of_a_group_stay(call: Any, session: Session) -> None:
    n = session.network
    demand = pd.Series(range(len(n.snapshots)), n.snapshots, dtype=float)
    n.groups.add("region", "north", demand=demand)
    call("edit_group", name="region", labels={"north": {"color": "red"}, "south": {}})
    assert session.network.groups.region.dynamic["demand"]["north"].sum() > 0


def test_a_label_of_its_own_leaves_the_others_with_their_bus(
    call: Any, session: Session
) -> None:
    call("edit_group", name="region", labels={"north": {}, "south": {}})
    call("assign_group", group="region", label="north", components=NORTH)
    assert group(call, "region")["north"]["members"] == 6
    load = [{"type": "Load", "name": "Berlin load"}]
    call("assign_group", group="region", components=load)
    assert "region" not in session.network.loads
    call("assign_group", group="region", label="south", components=load)

    def loads(label: str) -> set[str]:
        call("select", groups=[{"group": "region", "label": label}])
        return {ref["name"] for ref in session.selection if ref["type"] == "Load"}

    assert loads("north") == {"Hamburg load", "Hannover load"}
    munich = [{"type": "Bus", "name": "Munich"}]
    call("assign_group", group="region", label="north", components=munich)
    new = {"type": "Load", "name": "new", "values": {"bus": "Munich"}}
    call("create_components", components=[new])
    moved = {"type": "Load", "name": "Hamburg load", "values": {"bus": "Cologne"}}
    call("update_components", components=[moved])
    assert loads("north") == {"Hannover load", "Munich load", "new"}
    assert loads("south") == {"Berlin load"}
    call("assign_group", group="region", components=load)
    assert "region" not in session.network.loads


def test_only_the_given_values_change(call: Any, session: Session) -> None:
    labels = {
        "DE": {"code": "049", "eu": True, "size": "5"},
        "FR": {"code": "033", "eu": False, "size": 4},
    }
    call("edit_group", name="country", labels=labels)
    call("edit_group", name="country", labels={"DE": {"color": "red"}})
    assert group(call, "country")["DE"]["values"] == {
        "code": "049",
        "eu": True,
        "size": 5.0,
        "color": "red",
    }
    call("create_components", components=[{"type": "Bus", "name": "1"}])
    rows = {"a": {"bus": 1, "goal": 3}}
    call("edit_group", name="target", keys=["bus"], labels=rows)
    call("edit_group", name="target", labels={"a": {"color": "red"}})
    assert group(call, "target")["a"]["members"] == 1

    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    static = session.network.groups.country.static
    static.loc[("high", "DE"), "size"] = 99.0
    call("edit_group", name="country", labels={"FR": {"color": "blue"}})
    static = session.network.groups.country.static
    assert static["size"]["high", "DE"] == 99


def test_removed_labels_leave_other_groups(call: Any) -> None:
    call("edit_group", name="tso", labels={"T": {}})
    call("edit_group", name="region", labels={"north": {"tso": "T"}})
    call("edit_group", name="tso", remove=["T"])
    assert group(call, "region")["north"]["values"] == {"tso": ""}


def test_a_selected_group_follows_the_network(call: Any, session: Session) -> None:
    north = {"group": "region", "label": "north"}
    call("edit_group", name="region", labels={"north": {}, "empty": {}})
    found = call("select", groups=[{"group": "region", "label": "empty"}])
    assert found["note"]
    call("select")
    assert session.chosen["selected_groups"] == []
    call("assign_group", group="region", label="north", components=NORTH)
    call("select", groups=[north])
    before = names(session.selection)
    call("assign_group", group="region", components=NORTH[:1])
    assert session.chosen["selected_groups"] == [north]
    assert names(session.selection) < before
    call("undo")
    assert names(session.selection) == before
    # Without the group, its members stay selected.
    call("remove_group", name="region")
    assert session.chosen["selected_groups"] == []
    assert names(session.selection) == before


def test_a_composite_type_opens_to_its_composites(call: Any) -> None:
    kind = group(call, "composite_type")["hydrogen_storage"]
    assert (kind["members"], kind["has_inside"]) == (4, True)
    about = {"group": "composite_type", "label": "hydrogen_storage"}
    (found,) = call("get_groups", **about)["inside"]["labels"]
    assert (found["group"], found["name"]) == ("composite", "Hamburg storage")
    inside = call("get_groups", group="composite", label="Hamburg storage")["inside"]
    assert (inside["total_components"], inside["labels"]) == (4, [])


HEAT = {"heat": ["rural heat", "urban heat"], "power": ["AC"]}


@pytest.fixture
def heating(session: Session) -> None:
    n = session.network
    for carrier in ("rural heat", "urban heat"):
        n.add("Carrier", [carrier, f"{carrier} pump"])
        n.add("Bus", carrier, carrier=carrier)
        n.add("Load", carrier, bus=carrier, carrier=carrier, p_set=10)
        n.add(
            "Link",
            f"{carrier} pump",
            bus0="Hamburg",
            bus1=carrier,
            carrier=f"{carrier} pump",
            efficiency=3,
            p_nom=20,
        )


def by_sector(call: Any, metric: str = "withdrawal") -> dict[str, float]:
    found = call("get_analysis", metric=metric, group_by="sector")
    return {each["key"]: each["total"] for each in found["groups"]}


@pytest.mark.usefixtures("heating")
def test_one_call_combines_energy_carriers(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    solved = session.solved
    found = call("edit_group", name="sector", energy_carriers=HEAT)
    assert found["labels"] == ["heat", "power"]
    assert found["without_label"] == ["hydrogen"]
    assert group(call, "sector")["heat"]["members"] == 4

    # The results have it without another run. A heat pump takes no heat.
    assert not session.results_outdated and session.solved is not solved
    hours = session.network.snapshot_weightings.generators.sum()
    assert by_sector(call)["heat"] == pytest.approx(20 * hours)
    # Nothing of it is left after undo, and redo brings it back.
    call("undo")
    assert "sector" not in session.solved.groups
    with pytest.raises(ActionError, match="when it is applied"):
        by_sector(call)
    call("redo")
    assert "heat" in by_sector(call)

    call("edit_group", name="sector", energy_carriers={"": ["urban heat"]})
    assert group(call, "sector")["heat"]["members"] == 2
    assert list(group(call, "sector")) == ["heat", "power"]
    assert by_sector(call)["heat"] == pytest.approx(10 * hours)
    call("edit_group", name="sector", rename={"heat": "warm"})
    assert "warm" in by_sector(call)
    call("assign_group", group="sector", label="power", components=[NORTH[0]])
    call("remove_group", name="sector")
    assert not session.results_outdated
    assert "sector" not in session.solved.groups


@pytest.mark.usefixtures("heating")
def test_a_proposed_group_reaches_the_results(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    session.preview = True
    call("edit_group", actor="agent", name="sector", energy_carriers=HEAT)
    assert "sector" not in session.solved.groups
    call("apply_proposal", version=call("get_proposal")["version"])
    assert not session.results_outdated
    assert {"heat", "power"} <= by_sector(call).keys()


@pytest.mark.usefixtures("heating")
def test_energy_carriers_need_clear_labels(call: Any, session: Session) -> None:
    for wrong, message in (
        ({"heat": ["steam"]}, "no label 'steam'"),
        ({"a": ["AC"], "b": ["AC"]}, "only be in one label"),
        ({" ": ["AC"]}, "needs a name"),
    ):
        with pytest.raises(ActionError, match=message):
            call("edit_group", name="sector", energy_carriers=wrong)
    assert "sector" not in session.network.groups
    call("edit_group", name="sector", energy_carriers=HEAT)
    carrier = [{"type": "Carrier", "name": "AC"}]
    with pytest.raises(ActionError, match="energy_carriers"):
        call("assign_group", group="sector", label="heat", components=carrier)
    with pytest.raises(ActionError, match="is a group"):
        call("change_many", type="Bus", attribute="sector", change="set", value="heat")
    call("assign_group", group="carrier", label="AC", components=NORTH)


def test_results_follow_groups_with_keys(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    call("edit_group", name="region", labels={"north": {}})
    rows = {"0": {"region": "north", "carrier": "wind"}}
    call("edit_group", name="target", keys=["region", "carrier"], labels=rows)
    assert not session.results_outdated
    assert session.solved.groups["target"].keys == ("region", "carrier")
    call("undo")
    call("undo")
    assert not list(session.solved.groups._user_names)


def test_a_group_in_a_constraint_makes_results_outdated(
    call: Any, session: Session
) -> None:
    call("edit_group", name="region", labels={"north": {"goal": 1e9}})
    call("assign_group", group="region", label="north", components=NORTH)
    definition = """
constraints:
  region_goal:
    description: most power
    dims: [scenario, region, snapshot]
    expression: sum(generators_p, over=generator, by=generator[region]) <= region_goal
"""
    call("set_override", name="goal", definition=definition)
    call("optimize")
    call.wait_for_run()
    munich = [{"type": "Bus", "name": "Munich"}]
    call("assign_group", group="region", label="north", components=munich)
    assert session.results_outdated


def test_technologies_are_inputs(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    wind = [{"type": "Generator", "name": "Hamburg wind"}]
    call("assign_group", group="carrier", label="solar", components=wind)
    assert session.results_outdated


@pytest.mark.usefixtures("heating")
def test_charts_use_the_table_of_a_group(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    # One label is enough. The zones get their buses through the sectors.
    heat = {"heat": {"color": "#aa0011", "nice_name": "All heat"}}
    chosen = {"heat": HEAT["heat"]}
    call("edit_group", name="sector", labels=heat, energy_carriers=chosen)
    call("edit_group", name="domain", labels={"demand side": {}})
    call("edit_group", name="sector", labels={"heat": {"domain": "demand side"}})
    for source in ("withdrawal", "demand"):
        found = call("get_analysis", metric=source, group_by="sector")
        entry = {each["key"]: each for each in found["groups"]}["heat"]
        assert entry["label"] == "All heat" and entry["color"] == "#aa0011"
        found = call("get_analysis", metric=source, group_by="domain")
        assert "demand side" in {each["key"] for each in found["groups"]}

    # A file from someone else could have anything there.
    call("edit_group", name="sector", labels={"heat": {"color": "url(//x.org/a)"}})
    found = call("get_analysis", metric="demand", group_by="sector")
    assert all(each["color"].startswith("#") for each in found["groups"])


def test_a_group_of_an_attribute_is_not_lost(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    call("edit_group", name="location", labels={"north": {}})
    call("assign_group", group="location", label="north", components=NORTH)
    # The file has the results only if they are up to date.
    assert session.results_outdated
    call("save_network", path="located.nc")
    saved = pypsa.Network(session.workspace / "located.nc")
    assert saved.buses.location["Hamburg"] == "north"
    call("edit_group", name="unit", labels={"MWh": {}})
    values = {"type": "Bus", "name": "Hamburg", "values": {"unit": "MWh"}}
    call("update_components", components=[values])


@pytest.mark.usefixtures("heating")
def test_a_group_is_saved_with_the_results(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    call("edit_group", name="sector", energy_carriers=HEAT)
    call("save_network", path="grouped.nc")
    saved = pypsa.Network(session.workspace / "grouped.nc")
    assert saved.is_solved and saved.buses.sector["rural heat"] == "heat"
    assert list(saved.groups["sector"].static.index) == ["heat", "power"]


def test_groups_of_attributes_follow_other_edits(call: Any, session: Session) -> None:
    call("edit_group", name="location", labels={"north": {}, "south": {}})
    call("assign_group", group="location", label="north", components=NORTH)
    call("optimize")
    call.wait_for_run()
    # The buses without a location get that of their country.
    country = {"X": {"location": "south"}}
    chosen = {"X": ["AC", "hydrogen"]}
    call("edit_group", name="country", labels=country, energy_carriers=chosen)
    assert not session.results_outdated
    labels = session.network.buses.location
    assert set(labels) == {"north", "south"}
    assert session.solved.buses.location.to_dict() == labels.to_dict()
    call("undo")
    labels = session.network.buses.location
    assert session.solved.buses.location.to_dict() == labels.to_dict()


def totals(call: Any, metric: str = "supply", **options: Any) -> dict[str, float]:
    found = call("get_analysis", metric=metric, group_by="kind", **options)
    return {each["key"]: each["total"] for each in found["groups"]}


def test_technologies_alone_can_be_a_group(call: Any) -> None:
    call("optimize")
    call.wait_for_run()
    generators = [
        {"type": "Generator", "name": f"{name} {carrier}"}
        for name, carrier in (("Hamburg", "wind"), ("Munich", "solar"))
    ]
    before = call("get_analysis", metric="supply", group_by="name")["groups"]
    supply = {each["key"]: each["total"] for each in before}
    wanted = [each["name"] for each in generators]
    call("edit_group", name="kind", labels={"green": {}})
    call("assign_group", group="kind", label="green", components=generators)

    found = totals(call)
    assert found["green"] == pytest.approx(sum(supply.get(x, 0) for x in wanted))
    assert sum(found.values()) == pytest.approx(sum(supply.values()))
    only = totals(call, where={"kind": ["green"]})
    assert only == {"green": pytest.approx(found["green"])}
    # No bus has a label, so none of them has a place on the map.
    (kind,) = [
        each
        for each in call("get_analysis_choices")["groupings"]
        if each["key"] == "kind"
    ]
    assert not kind["is_place"]
    counts = {each["key"]: each["components"] for each in kind["values"]}
    assert counts["green"] == 2


def test_an_own_label_wins_over_that_of_the_bus(call: Any, session: Session) -> None:
    session.network.add(
        "Link", ["cable", "tie"], bus0="Hamburg", bus1="Munich", carrier="DC", p_nom=9
    )
    call("optimize")
    call.wait_for_run()
    call("edit_group", name="kind", labels={"north": {}, "green": {}, "wire": {}})
    call("assign_group", group="kind", label="north", components=NORTH)
    wind = [{"type": "Generator", "name": "Hamburg wind"}]
    chosen = {"where": {"type": ["Generator"]}}
    everything = totals(call, **chosen)
    call("assign_group", group="kind", label="green", components=wind)
    found = totals(call, **chosen)
    assert found["green"] > 0
    assert found["green"] + found.get("north", 0) == pytest.approx(everything["north"])

    # The other link still belongs to the north at one end only.
    cable = [{"type": "Link", "name": "cable"}]
    call("assign_group", group="kind", label="wire", components=cable)
    rows = facts_of(session.solved).rows
    kinds = (
        rows[rows.name.isin(["cable", "tie"])]
        .set_index(["name", "port"], drop=True)
        .kind
    )
    assert kinds.to_dict() == {
        ("cable", "0"): "wire",
        ("cable", "1"): "wire",
        ("tie", "0"): "north",
        ("tie", "1"): "",
    }


def test_lines_on_the_map_go_from_bus_to_bus(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    call("edit_group", name="kind", labels={"north": {}, "south": {}, "wire": {}})
    places = {"north": ["Hamburg", "Hannover"], "south": ["Munich", "Cologne"]}
    for label, buses in places.items():
        chosen = [{"type": "Bus", "name": name} for name in buses]
        call("assign_group", group="kind", label=label, components=chosen)

    def lines() -> Any:
        asked = {"metric": "supply", "group_by": "kind", "lines": "flow"}
        return call("get_analysis", **asked)["map_lines"]["lines"]

    before = lines()
    assert before
    chosen = [{"type": "Line", "name": x} for x in session.network.lines.index]
    call("assign_group", group="kind", label="wire", components=chosen)
    assert lines() == before


def test_a_group_with_two_ways_to_it_breaks_nothing(call: Any) -> None:
    buses = [
        {"type": "Bus", "name": each["name"]}
        for each in call("get_components", type="Bus")["items"]
    ]
    wind = [{"type": "Generator", "name": "Hamburg wind"}]
    call("edit_group", name="kind", labels={"a": {}, "b": {}})
    call("assign_group", group="kind", label="b", components=wind)
    for name in ("country", "operator"):
        call("edit_group", name=name, labels={"one": {"kind": "a"}})
        call("assign_group", group=name, label="one", components=buses)
    call("optimize")
    call.wait_for_run()
    assert call("get_analysis", metric="supply")["groups"]
    assert totals(call)["b"] > 0


def test_without_a_label_there_is_none_of_the_outer_group(
    call: Any, session: Session
) -> None:
    call("edit_group", name="kind", labels={"zone": {}})
    call("edit_group", name="region", labels={"north": {"kind": "zone"}})
    call("assign_group", group="region", label="north", components=NORTH)
    wind = [{"type": "Generator", "name": "Hamburg wind"}]
    call("assign_group", group="region", components=wind)
    call("optimize")
    call.wait_for_run()
    rows = facts_of(session.solved).rows
    assert rows.loc[("Generator", "Hamburg wind", ""), "kind"] == ""
    loads = rows[(rows.type == "Load") & (rows.bus == "Hamburg")]
    assert list(loads.kind) == ["zone"]


def test_a_place_in_one_network_is_one_in_any_order() -> None:
    networks, kept = [], []
    for type_ in ("Bus", "Generator"):
        n = pypsa.Network()
        n.add("Bus", ["a", "b"], x=[1, 2], y=[1, 2])
        n.add("Generator", "g", bus="a", carrier="Bus Bar")
        n.groups.add("kind", ["one"])
        n.components[type_].static["kind"] = "one"
        networks.append(InputFacts(n))
        # The facts only know their network for as long as somebody else has it.
        kept.append(n)
    for order in (networks, networks[::-1]):
        found = choices.choices(order, order[0].n)["groupings"]
        (kind,) = [each for each in found if each["key"] == "kind"]
        assert kind["is_place"]
        counts = {each["key"]: each["components"] for each in kind["values"]}
        assert counts == {"one": 3, "": 2}


def test_an_unknown_technology_is_not_like_the_rest() -> None:
    n = pypsa.Network()
    assert carriers.color(n, "xyz") != carriers.OTHER
    assert carriers.color(n, "") == carriers.OTHER


def test_one_call_combines_technologies(call: Any, session: Session) -> None:
    n = session.network
    carriers = {"plants": ["wind", "lignite"]}
    call("edit_group", name="kind", technologies=carriers)
    found = groups.members(n, "kind")["plants"]
    wanted = n.generators.index[n.generators.carrier.isin(carriers["plants"])]
    assert {name for type_, name in found if type_ == "Generator"} == set(wanted)
    assert not any(type_ == "Bus" for type_, _ in found)
    call("edit_group", name="kind", technologies={"": ["wind"]})
    left = {name for _, name in groups.members(n, "kind")["plants"]}
    assert left == set(n.generators.index[n.generators.carrier == "lignite"])
    with pytest.raises(ActionError, match="only be in one"):
        call("edit_group", name="kind", technologies={"a": ["wind"], "b": ["wind"]})
