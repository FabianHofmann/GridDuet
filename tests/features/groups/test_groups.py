from pathlib import Path
from typing import Any

import pandas as pd
import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session

NORTH = [{"type": "Bus", "name": name} for name in ("Hamburg", "Hannover")]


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
