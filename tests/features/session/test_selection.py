from typing import Any

import pytest

from gridduet.core import groups
from gridduet.core.grid import ActionError
from gridduet.core.selection import loose
from gridduet.core.session import Session

WIND = {"group": "carrier", "label": "wind"}
GAS = {"group": "carrier", "label": "gas"}
AC = {"group": "bus_carrier", "label": "AC"}
STORAGE = {"group": "composite", "label": "Hamburg storage"}
MUNICH_GAS = {"type": "Generator", "name": "Munich gas"}
FRANKFURT_GAS = {"type": "Generator", "name": "Frankfurt gas"}


@pytest.fixture(autouse=True)
def example(call: Any) -> None:
    call("new_network", template="example")


def picked(session: Session) -> tuple[list[Any], list[Any]]:
    return session.chosen["selected_groups"], session.chosen["selected_components"]


def names(session: Session) -> list[str]:
    return sorted(ref["name"] for ref in session.selection)


def test_a_mix_is_everything_in_any_item(call: Any, session: Session) -> None:
    call("select", groups=[WIND, GAS], components=[MUNICH_GAS])
    assert names(session) == ["Frankfurt gas", "Hamburg wind", "Munich gas"]
    assert picked(session) == ([WIND, GAS], [MUNICH_GAS])


def test_toggle_adds_an_item_and_takes_it_out(call: Any, session: Session) -> None:
    call("select", groups=[WIND])
    call("select", groups=[GAS], mode="toggle")
    call("select", components=[MUNICH_GAS], mode="add")
    call("select", groups=[GAS], mode="toggle")
    # What was picked beside the group stays.
    assert picked(session) == ([WIND], [MUNICH_GAS])
    call("select", components=[MUNICH_GAS], mode="toggle")
    call("select", groups=[WIND], mode="toggle")
    assert session.selection == []


def test_a_group_can_lose_a_member(call: Any, session: Session) -> None:
    call("select", groups=[GAS, AC, WIND])
    call("select", components=[MUNICH_GAS], mode="toggle")
    # It was in two of them. The third stays whole.
    assert session.chosen["selected_groups"] == [WIND]
    assert "Munich gas" not in names(session)
    assert "Frankfurt gas" in names(session)
    # A group that is only a part of another one can go, too.
    call("select", groups=[AC])
    call("select", groups=[GAS], mode="remove")
    assert not {"Munich gas", "Frankfurt gas"} & set(names(session))


def test_a_composite_is_one_element(call: Any, session: Session) -> None:
    call("select", groups=[STORAGE])
    parts = list(session.selection)
    call("select", components=parts)
    call("select", groups=[STORAGE], mode="toggle")
    assert session.selection == []
    call("select", groups=[STORAGE], components=[MUNICH_GAS])
    call("select", components=parts[:1], mode="toggle")
    assert len(session.selection) == len(parts)
    assert picked(session)[0] == []


def test_a_mix_shows_composites_as_one(call: Any, session: Session) -> None:
    call("optimize")
    call.wait_for_run()
    call("select", groups=[STORAGE, WIND])
    call("show_statistics", metric="total_cost")
    shown = session.view_requests[-1]["arguments"]["components"]
    assert [ref["type"] for ref in shown] == ["Composite", "Generator"]
    call("show_overview", components=[*shown, MUNICH_GAS])
    assert picked(session)[0] == [STORAGE]
    assert len(picked(session)[1]) == 2


def test_items_follow_the_network(call: Any, session: Session) -> None:
    call("select", groups=[WIND], components=[FRANKFURT_GAS])
    new = {"type": "Generator", "name": "Bremen wind"}
    values = {"bus": "Berlin", "carrier": "wind"}
    call("create_components", components=[new | {"values": values}])
    assert "Bremen wind" in names(session)
    call("undo")
    assert "Bremen wind" not in names(session)
    renamed = {"type": "Carrier", "name": "wind", "new_name": "onshore"}
    call("update_components", components=[renamed])
    assert session.chosen["selected_groups"] == [
        {"group": "carrier", "label": "onshore"}
    ]
    assert "Hamburg wind" in names(session)
    call("undo")
    # The label is gone, but what it stood for is still there.
    assert names(session) == ["Frankfurt gas", "Hamburg wind"]


def test_what_is_only_proposed_changes_no_selection(
    call: Any, session: Session
) -> None:
    session.preview = True
    call("select", groups=[GAS])
    renamed = {**MUNICH_GAS, "new_name": "CCGT"}
    call("update_components", actor="agent", components=[renamed])
    assert names(session) == ["Frankfurt gas", "Munich gas"]


def test_unknown_items_are_refused(call: Any) -> None:
    for wrong in ("coal", "composite"):
        group = "composite" if wrong == "composite" else "carrier"
        with pytest.raises(ActionError, match="no "):
            call("select", groups=[{"group": group, "label": "coal"}], mode="add")


def test_items_follow_new_names(call: Any, session: Session) -> None:
    berlin = {"group": "bus", "label": "Berlin"}
    bus = {"type": "Bus", "name": "Berlin"}
    call("select", groups=[berlin], components=[MUNICH_GAS])
    before = names(session)
    renames = [bus | {"new_name": "B2"}, MUNICH_GAS | {"new_name": "CCGT"}]
    b2 = {"group": "bus", "label": "B2"}
    after = sorted({*before, "B2", "CCGT"} - {"Berlin", "Munich gas"})

    call("update_components", components=renames)
    assert (session.chosen["selected_groups"], names(session)) == ([b2], after)
    call("undo")
    assert (session.chosen["selected_groups"], names(session)) == ([berlin], before)
    call("redo")
    assert (session.chosen["selected_groups"], names(session)) == ([b2], after)
    call("undo")

    # The same for what the agent proposes, once it is applied.
    session.preview = True
    call("update_components", actor="agent", components=renames)
    assert names(session) == before
    assert session.proposal is not None
    call("apply_proposal", version=session.proposal.state_id)
    assert (session.chosen["selected_groups"], names(session)) == ([b2], after)
    call("undo")
    assert (session.chosen["selected_groups"], names(session)) == ([berlin], before)


def test_a_label_of_an_added_group_follows_its_name(
    call: Any, session: Session
) -> None:
    call("edit_group", name="country", labels={"DE": {}})
    bus = {"type": "Bus", "name": "Berlin"}
    call("assign_group", group="country", label="DE", components=[bus])
    call("select", groups=[{"group": "country", "label": "DE"}])
    call("edit_group", name="country", rename={"DE": "Germany"})
    germany = {"group": "country", "label": "Germany"}
    assert picked(session) == ([germany], [])


def test_many_composites_are_read_once(
    call: Any, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []
    read = groups.instances
    monkeypatch.setattr(groups, "instances", lambda n: calls.append(1) or read(n))
    call("select", groups=[STORAGE] * 50, mode="toggle")
    # Once to check the names, and once to find the parts.
    assert len(calls) == 2


def test_a_composite_type_is_all_of_its_composites(call: Any, session: Session) -> None:
    kind = {"group": "composite_type", "label": "hydrogen_storage"}
    south = {"group": "composite", "label": "South"}
    values = {"bus": "Munich", "min_hours": 20}
    call("edit_composite", type="hydrogen_storage", name="South", values=values)
    call("select", groups=[kind, WIND])
    assert len(session.selection) == 9
    assert loose(session.network, session.chosen) == (
        ["Hamburg storage", "South"],
        [{"type": "Generator", "name": "Hamburg wind"}],
    )
    # Without one of them, the other is still one element.
    call("select", groups=[STORAGE], mode="toggle")
    assert picked(session) == ([south, WIND], [])
    call("select", groups=[kind])
    call("select", components=[{"type": "Store", "name": "South tank"}], mode="remove")
    assert session.chosen["selected_groups"] == [STORAGE]
    assert loose(session.network, session.chosen)[0] == ["Hamburg storage"]
    assert len(session.selection) == 7
    with pytest.raises(ActionError, match="no composite type 'Nope'"):
        call("select", groups=[{"group": "composite_type", "label": "Nope"}])


def test_a_long_wait_is_no_error(call: Any) -> None:
    assert call("get_state", wait=500)["optimization"] is None
