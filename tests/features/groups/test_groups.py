from pathlib import Path
from typing import Any

import pandas as pd
import pypsa
import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

NORTH = [{"type": "Bus", "name": name} for name in ("Hamburg", "Hannover")]


def group(call: Any, name: str) -> dict[str, Any]:
    (found,) = call("get_groups", group=name)["groups"]
    return {label["name"]: label for label in found["labels"]}


def test_carriers_and_buses_are_groups(call: Any, session: Session) -> None:
    assert group(call, "carrier")["lignite"]["members"] == 2
    assert group(call, "bus")["Munich"]["members"] == 7
    call("select_group", group="carrier", label="lignite")
    assert [ref["name"] for ref in session.selection] == [
        "Berlin lignite",
        "Cologne lignite",
    ]
    state = call("get_state")
    assert state["selected_group"] == {"group": "carrier", "label": "lignite"}
    call("select_group", group="carrier", label="solar", add=True)
    assert len(session.selection) == 3
    assert call("get_state")["selected_group"] is None
    with pytest.raises(ActionError, match="no label"):
        call("select_group", group="carrier", label="coal")


def test_components_follow_their_bus(call: Any, session: Session) -> None:
    call("edit_group", name="region", labels={"north": {"tso": "A"}, "south": {}})
    call("assign_group", group="region", label="north", components=NORTH)
    call("select_group", group="region", label="north")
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
    assert len(call("get_groups")["groups"]) == 2


def test_a_column_becomes_a_group(call: Any, session: Session) -> None:
    session.network.buses["country"] = ["DE", "DE", "FR", "FR", "FR", ""]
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
    call("select_group", group="region", label="north")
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
        call("select_group", group="region", label=label)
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


def test_a_selected_group_ends(call: Any, session: Session) -> None:
    call("edit_group", name="region", labels={"north": {}, "empty": {}})
    call("select_group", group="region", label="empty")
    call("select", components=[])
    assert session.selected_group is None
    call("assign_group", group="region", label="north", components=NORTH)
    call("select_group", group="region", label="north")
    call("assign_group", group="region", components=NORTH[:1])
    assert session.selected_group is None
    call("select_group", group="region", label="north")
    call("remove_group", name="region")
    assert session.selected_group is None
