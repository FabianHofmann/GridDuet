"""Several open networks, of which one is shown."""

from typing import Any

import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

HUB = {"type": "Bus", "name": "Hub", "values": {"x": 9.0, "y": 51.0}}


def networks(call: Any) -> dict[str, Any]:
    return {each["name"]: each for each in call("get_state")["networks"]}


@pytest.fixture
def two(call: Any) -> tuple[Any, int, int]:
    """The empty network "Base" and a copy of it, which is shown."""
    base = call("new_network")["id"]
    call("rename_network", network=base, name="Base")
    return call, base, call("duplicate_network", name="Variant")["id"]


def test_only_the_untouched_example_makes_room(call: Any) -> None:
    call("new_network")
    assert list(networks(call)) == ["New network"]
    call("new_network")
    assert list(networks(call)) == ["New network", "New network (2)"]


def test_a_changed_example_stays(call: Any) -> None:
    call("create_components", components=[HUB])
    call("new_network")
    assert len(networks(call)) == 2


def test_each_network_has_its_own_changes_and_undo(two: Any) -> None:
    call, base, variant = two
    call("create_components", components=[HUB])
    call("show_cases", networks=[base])
    assert "Hub" not in call.names("Bus")
    assert call("get_state")["next_undo"] is None
    with pytest.raises(ActionError, match="nothing to undo"):
        call("undo")
    call("show_cases", networks=[variant])
    assert "Hub" in call.names("Bus")
    call("undo")
    assert "Hub" not in call.names("Bus")


def test_a_selection_stays_as_far_as_it_exists(call: Any) -> None:
    first = call("new_network", template="example")["id"]
    name = min(call.names("Generator"))
    second = call("duplicate_network")["id"]
    call("create_components", components=[HUB])
    both = [{"type": "Generator", "name": name}, {"type": "Bus", "name": "Hub"}]
    call("select", components=both)
    call("show_cases", networks=[first])
    assert call("get_state")["selection"] == both[:1]
    call("show_cases", networks=[second])
    assert call("get_state")["selection"] == both[:1]


def test_a_copy_has_the_results(call: Any) -> None:
    call("new_network", template="example")
    call("optimize")
    call.wait_for_run()
    call("duplicate_network", name="Copy")
    assert networks(call)["Copy"]["status"] == "solved"
    call("create_components", components=[HUB])
    assert {name: n["status"] for name, n in networks(call).items()} == {
        next(iter(networks(call))): "solved",
        "Copy": "outdated",
    }


def test_a_kept_run_has_the_inputs_of_that_run(call: Any) -> None:
    call("new_network", template="example")
    with pytest.raises(ActionError, match="no results"):
        call("duplicate_network", last_run=True)
    call("optimize")
    call.wait_for_run()
    shown = call("get_state")["network"]["id"]
    call("create_components", components=[HUB])
    kept = call("duplicate_network", last_run=True)
    assert ", run at " in kept["name"]
    assert kept["status"] == "solved"
    assert call("get_state")["network"]["id"] == shown
    call("show_cases", networks=[kept["id"]])
    assert "Hub" not in call.names("Bus")
    assert call("get_results")["outdated"] is False


def test_closing_asks_only_for_unsaved_changes(two: Any, session: Session) -> None:
    call, base, variant = two
    call("save_network", path="variant.nc")
    assert [each["id"] for each in call("close_network", network=variant)] == [base]
    assert session.document.id == base
    with pytest.raises(ActionError, match="only open network"):
        call.confirm(call("close_network", network=base))


def test_closing_asks_for_results_that_are_in_no_file(call: Any) -> None:
    call("new_network", template="example")
    id_ = call("save_network", path="a.nc") and call("get_state")["network"]["id"]
    call("optimize")
    call.wait_for_run()
    call("new_network")
    waiting = call("close_network", network=id_)
    assert waiting["reason"].endswith("This loses results that are in no file.")
    call("show_cases", networks=[id_])
    call("save_network")
    assert len(call("close_network", network=id_)) == 1
    # They are in the file that is opened again.
    again = call("load_network", path="a.nc")["id"]
    call("show_cases", networks=[again])
    assert isinstance(call("close_network", network=again), list)


def test_the_next_compared_network_shows_when_the_first_closes(two: Any) -> None:
    call, base, variant = two
    third = call("duplicate_network", name="Third")["id"]
    call("show_cases", networks=[base, third, variant], difference="network")
    call.confirm(call("close_network", network=base))
    state = call("get_state")
    assert state["network"]["id"] == third
    assert state["parts"]["cases"]["networks"] == [third, variant]
    assert state["parts"]["cases"]["difference"] == "network"


def test_a_request_to_close_belongs_to_that_network(two: Any, session: Session) -> None:
    call, base, variant = two
    third = call("duplicate_network", name="Third")["id"]
    waiting = call("close_network", actor="agent", network=base)
    assert [p.network for p in session.pending.values()] == [base]
    call.confirm(call("close_network", network=third))
    call.confirm(waiting)
    assert [d.id for d in session.documents] == [variant]


def test_a_rename_elsewhere_leaves_the_selection(call: Any, session: Session) -> None:
    first = call("new_network", template="example")["id"]
    name = min(call.names("Generator"))
    call("duplicate_network")
    session.preview = True
    call("get_state", actor="agent")
    change = {"type": "Generator", "name": name, "new_name": "Renamed"}
    call("update_components", actor="agent", components=[change])
    version = call("get_state")["proposal"]["version"]
    waiting = call("apply_proposal", actor="agent", version=version)
    call("show_cases", networks=[first])
    chosen = [{"type": "Generator", "name": name}]
    call("select", components=chosen)
    call.confirm(waiting)
    assert call("get_state")["selection"] == chosen


def test_closing_another_network_leaves_the_shown_one(two: Any) -> None:
    call, base, variant = two
    call("show_cases", networks=[variant, base], difference="network")
    call.confirm(call("close_network", network=base))
    state = call("get_state")
    assert state["network"]["id"] == variant
    assert state["parts"]["cases"]["networks"] == [variant]
    assert state["parts"]["cases"]["difference"] is None


def test_an_open_file_is_read_again_in_its_place(call: Any) -> None:
    call("save_network", path="a.nc")
    call("new_network")
    call("load_network", path="a.nc")
    assert len(networks(call)) == 2
    call("create_components", components=[HUB])
    call.confirm(call("load_network", path="a.nc"))
    assert "Hub" not in call.names("Bus")
    assert len(networks(call)) == 2


def test_no_two_networks_have_the_same_file(two: Any) -> None:
    call, base, _ = two
    call("save_network", path="variant.nc")
    call("show_cases", networks=[base])
    with pytest.raises(ActionError, match="'Variant', which is open"):
        call("save_network", path="variant.nc")


def test_a_name_is_saved_and_no_reason_to_optimize_again(call: Any) -> None:
    call("new_network", template="example")
    call("optimize")
    call.wait_for_run()
    call("save_network", path="a.nc")
    id_ = call("get_state")["network"]["id"]
    renamed = call("rename_network", network=id_, name="Coal exit")
    assert (renamed["status"], renamed["unsaved_changes"]) == ("solved", True)
    call("save_network")
    assert call("load_network", path="a.nc")["name"] == "Coal exit"


def test_a_run_goes_on_while_another_network_is_shown(call: Any) -> None:
    first = call("new_network", template="example")["id"]
    second = call("duplicate_network", name="Copy")["id"]
    call("optimize")
    call("show_cases", networks=[first])
    assert call("get_state")["optimization"] is None
    with pytest.raises(ActionError, match="of 'Copy' is running"):
        call("optimize")
    call("show_cases", networks=[second])
    call.wait_for_run()
    call("show_cases", networks=[first])
    assert {n["id"]: n["status"] for n in networks(call).values()} == {
        first: "unsolved",
        second: "solved",
    }
    assert call("get_state")["log"][-2]["network"] == second


def test_a_confirmation_is_about_its_network(two: Any, session: Session) -> None:
    call, base, variant = two
    call("save_network", path="other.nc")
    call("save_network", path="variant.nc")
    call("create_components", components=[HUB])
    waiting = call("save_network", path="other.nc")
    call("show_cases", networks=[base])
    call.confirm(waiting)
    assert session.document.id == base
    paths = {d.id: d.path for d in session.documents}
    assert paths == {base: None, variant: "other.nc"}


def test_the_agent_does_not_change_a_network_that_it_does_not_know(two: Any) -> None:
    call, base, variant = two
    call("get_state", actor="agent")
    call("show_cases", networks=[base])
    for name, arguments in [
        ("create_components", {"components": [HUB]}),
        ("get_components", {}),
    ]:
        with pytest.raises(ActionError, match="now shows the network 'Base'"):
            call(name, actor="agent", **arguments)
    call("get_state", actor="agent")
    call("create_components", actor="agent", components=[HUB])
    call("show_cases", actor="agent", networks=[variant])
    assert "Hub" not in call.names("Bus")
    call("create_components", actor="agent", components=[HUB])


def test_the_agent_must_be_told_which_network_is_shown(two: Any) -> None:
    """What does not say so, or fails, is not enough."""
    call, base, variant = two
    call("get_state", actor="agent")
    call("show_cases", networks=[base])
    call("rename_network", actor="agent", network=variant, name="Other")
    with pytest.raises(ActionError, match="does not exist"):
        call("load_network", actor="agent", path="nope.nc")
    with pytest.raises(ActionError, match="now shows the network 'Base'"):
        call("create_components", actor="agent", components=[HUB])


def test_a_proposal_waits_in_its_network(two: Any, session: Session) -> None:
    call, base, variant = two
    session.preview = True
    call("create_components", actor="agent", components=[HUB])
    call("show_cases", networks=[base])
    assert call("get_state")["proposal"] is None
    assert networks(call)["Variant"]["has_proposal"]
    call("show_cases", networks=[variant])
    call("apply_proposal", version=call("get_state")["proposal"]["version"])
    assert "Hub" in call.names("Bus")
