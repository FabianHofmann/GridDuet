from typing import Any

import pytest

from gridduet.core import grid, proposal
from gridduet.core.grid import ActionError
from gridduet.core.parts import copy_network
from gridduet.core.proposal import compare
from gridduet.core.session import Session

BREMEN = {"type": "Bus", "name": "Bremen", "values": {"x": 8.8, "y": 53.08}}
WIND = {"type": "Generator", "name": "Wind", "values": {"bus": "Bremen", "p_nom": 500}}


@pytest.fixture
def agent(call: Any, session: Session) -> Any:
    session.preview = True

    def act(action: str, **arguments: Any) -> Any:
        return call(action, actor="agent", **arguments)

    return act


def edit(name: str, **values: Any) -> dict[str, Any]:
    return {"components": [{"type": "Generator", "name": name, "values": values}]}


def test_changes_wait_until_they_are_applied(
    agent: Any, call: Any, session: Session
) -> None:
    before = session.state_id
    agent("create_components", components=[BREMEN])
    agent("create_components", components=[WIND])
    agent("change_many", type="Load", attribute="p_set", change="multiply", value=2)
    agent("delete_components", components=[{"type": "Bus", "name": "Munich"}])
    assert "Bremen" in {i["name"] for i in agent("get_components", type="Bus")["items"]}
    assert "Bremen" not in call.names("Bus")
    assert session.state_id == before
    assert session.pending == {}

    info = agent("propose_changes", title="Move Munich to Bremen", then="optimize")
    assert info["counts"]["added"] == 2
    preview = call("get_proposal")
    kinds = {(c["type"], c["name"]): c["kind"] for c in preview["changes"]}
    assert kinds["Bus", "Bremen"] == "added"
    assert kinds["Load", "Berlin load"] == "changed"
    assert kinds["Generator", "Munich gas"] == "removed"
    items = {item["name"]: item for item in preview["items"]}
    assert items["Wind"]["values"]["p_nom"] == 500
    assert "Munich" not in items

    call("apply_proposal", version=preview["version"])
    assert "Bremen" in call.names("Bus")
    assert "Munich" not in call.names("Bus")
    assert session.proposal is None
    call("undo")
    assert "Munich" in call.names("Bus")
    assert session.state_id == before
    call("redo")
    assert "Munich" not in call.names("Bus")


def test_values_are_compared(agent: Any, call: Any, session: Session) -> None:
    hours = len(session.network.snapshots)
    agent(
        "update_components", **edit("Berlin lignite", p_nom=1, p_max_pu=[0.5] * hours)
    )
    agent("update_components", **edit("Hamburg wind", p_max_pu=1))
    agent("update_components", **edit("Munich solar", p_nom=4500))  # As it is.
    changes = {c["name"]: c["values"] for c in call("get_proposal")["changes"]}
    assert set(changes) == {"Berlin lignite", "Hamburg wind"}
    lignite = {v["attribute"]: v for v in changes["Berlin lignite"]}
    assert (lignite["p_nom"]["before"], lignite["p_nom"]["after"]) == (2500, 1)
    assert not lignite["p_max_pu"]["series_before"]
    assert lignite["p_max_pu"]["series_after"]
    assert lignite["p_max_pu"]["after"] == 0.5
    [wind] = changes["Hamburg wind"]
    assert wind["series_before"]
    assert not wind["series_after"]


def test_the_proposal_follows_changes_of_the_human(
    agent: Any, call: Any, session: Session
) -> None:
    agent("update_components", **edit("Berlin lignite", p_nom=1))
    agent("update_components", **edit("Munich gas", p_nom=2))
    seen = call("get_proposal")["version"]
    call("update_components", **edit("Cologne lignite", p_nom=3))
    call.confirm(
        call("delete_components", components=[{"type": "Bus", "name": "Munich"}])
    )
    with pytest.raises(ActionError, match="Look at it again"):
        call("apply_proposal", version=seen)
    info = session.summary(0)["proposal"]
    assert info is not None
    assert len(info["steps"]) == 1
    assert "Munich gas" in info["dropped"][0]
    assert info["counts"] == {"added": 0, "changed": 1, "removed": 0}
    call("apply_proposal", version=info["version"])
    p_nom = session.network.generators.p_nom
    assert (p_nom["Berlin lignite"], p_nom["Cologne lignite"]) == (1, 3)


def test_the_agent_undoes_its_own_steps(
    agent: Any, call: Any, session: Session
) -> None:
    call("update_components", **edit("Berlin lignite", p_nom=7))
    agent("create_components", components=[BREMEN])
    agent("create_components", components=[WIND])
    agent("undo")
    assert [c["name"] for c in call("get_proposal")["changes"]] == ["Bremen"]
    agent("undo")
    assert session.proposal is None
    assert session.network.generators.p_nom["Berlin lignite"] == 7
    # A change of the human is not the agent's to take back.
    assert agent("undo")["status"] == "waiting_for_confirmation"
    assert session.network.generators.p_nom["Berlin lignite"] == 7


def test_nothing_else_happens_while_changes_wait(
    agent: Any, call: Any, session: Session
) -> None:
    agent("create_components", components=[BREMEN])
    for action, arguments in {
        "optimize": {},
        "save_network": {"path": "x.nc"},
        "duplicate_network": {},
        "redo": {},
    }.items():
        with pytest.raises(ActionError, match="propose_changes"):
            agent(action, **arguments)
    call("save_network", path="x.nc")
    assert (
        "Bremen"
        in agent("get_components", type="Bus", names=["Bremen"])["items"][0]["name"]
    )
    call("new_network")
    assert session.proposal is None
    first = session.documents[0]
    assert first.proposal is not None
    call.confirm(call("load_network", path="x.nc"))
    assert first not in session.documents and session.proposal is None


def test_the_human_confirms_what_the_agent_applies(
    agent: Any, call: Any, session: Session
) -> None:
    agent("create_components", components=[BREMEN])
    with pytest.raises(ActionError, match="has changed"):
        agent("apply_proposal", version=0)
    version = agent("get_state")["proposal"]["version"]
    waiting = agent("apply_proposal", version=version)
    assert "Bremen" not in call.names("Bus")
    call.confirm(waiting, approve=False)
    assert session.proposal is not None
    waiting = agent("apply_proposal", version=version)
    agent("delete_components", components=[{"type": "Load", "name": "Berlin load"}])
    assert not session.pending
    with pytest.raises(ActionError, match="does not exist"):
        call.confirm(waiting)
    assert "Bremen" not in call.names("Bus")
    version = agent("get_state")["proposal"]["version"]
    agent("propose_changes", title="Only a bus")
    waiting = agent("apply_proposal", version=version)
    assert "1 removed: Load 'Berlin load'" in waiting["reason"]
    call.confirm(waiting)
    assert "Bremen" in call.names("Bus")


def test_only_the_human_ends_the_preview(
    agent: Any, call: Any, session: Session
) -> None:
    waiting = agent("set_preview", on=False)
    assert session.preview
    call.confirm(waiting)
    assert not session.preview
    agent("set_preview", on=True)
    assert session.preview


def test_the_agent_discards_its_changes(agent: Any, session: Session) -> None:
    agent("create_components", components=[BREMEN])
    assert agent("get_proposal")["total"] == 1
    agent("discard_proposal")
    assert session.proposal is None
    with pytest.raises(ActionError, match="You have discarded"):
        agent("propose_changes", title="Late")


def test_a_failed_change_leaves_no_proposal(agent: Any, session: Session) -> None:
    with pytest.raises(ActionError, match="does not exist"):
        agent("create_components", components=[WIND])
    assert session.proposal is None
    agent("create_components", components=[BREMEN])
    version = session.proposal and session.proposal.state_id
    with pytest.raises(ActionError, match="already exists"):
        agent("create_components", components=[BREMEN])
    assert session.proposal and session.proposal.state_id == version


def test_the_selection_of_the_human_stays(
    agent: Any, call: Any, session: Session
) -> None:
    ref = {"type": "Generator", "name": "Munich gas"}
    call("select", components=[ref])
    agent("update_components", components=[ref | {"new_name": "Gas"}])
    agent("delete_components", components=[{"type": "Bus", "name": "Munich"}])
    assert session.selection == [ref]


def test_discard_and_direct_changes(agent: Any, call: Any, session: Session) -> None:
    agent("create_components", components=[BREMEN])
    call("discard_proposal")
    assert "Bremen" not in call.names("Bus")
    call("set_preview", on=False)
    agent("create_components", components=[BREMEN])
    assert "Bremen" in call.names("Bus")
    with pytest.raises(ActionError, match="applied already"):
        agent("propose_changes", title="Late")
    gone = agent("delete_components", components=[{"type": "Bus", "name": "Bremen"}])
    assert gone["status"] == "waiting_for_confirmation"


def test_an_approved_undo_is_the_one_that_was_asked_for(
    agent: Any, call: Any, session: Session
) -> None:
    call("update_components", **edit("Berlin lignite", p_nom=7))
    request = agent("undo")
    agent("create_components", components=[BREMEN])
    call.confirm(request)
    assert session.network.generators.p_nom["Berlin lignite"] == 2500
    assert [c["name"] for c in call("get_proposal")["changes"]] == ["Bremen"]


def test_the_agent_cannot_close_a_network_alone(agent: Any, session: Session) -> None:
    first = session.document.id
    agent("save_network", path="x.nc")
    agent("new_network")
    waiting = agent("close_network", network=first)
    assert waiting["status"] == "waiting_for_confirmation"


def test_a_step_returns_when_it_fits_again(
    agent: Any, call: Any, session: Session
) -> None:
    agent("update_components", **edit("Munich gas", p_nom=2))
    agent("update_components", **edit("Berlin lignite", p_nom=1))
    call.confirm(
        call("delete_components", components=[{"type": "Bus", "name": "Munich"}])
    )
    assert session.proposal and len(session.proposal.dropped) == 1
    call("undo")
    assert session.proposal.dropped == []
    names = {c["name"] for c in call("get_proposal")["changes"]}
    assert names == {"Munich gas", "Berlin lignite"}


def test_the_agent_learns_that_its_changes_were_applied(
    agent: Any, call: Any, session: Session
) -> None:
    agent("create_components", components=[BREMEN])
    info = session.summary(0)["proposal"]
    assert info and not info["is_complete"]
    call("apply_proposal", version=info["version"])
    with pytest.raises(ActionError, match="applied your last changes already"):
        agent("propose_changes", title="Add Bremen")


def test_the_quick_look_misses_no_change(
    session: Session, call: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = copy_network(session.network)
    hours = len(old.snapshots)
    call(
        "update_components",
        components=[
            {"type": "Generator", "name": "Munich gas", "values": {"p_nom": 1}},
            {"type": "Load", "name": "Berlin load", "values": {"p_set": [5] * hours}},
            {"type": "Bus", "name": "Berlin", "values": {"unit": "MWh"}},
        ],
    )
    call("delete_components", components=[{"type": "Line", "name": "Berlin-Munich"}])
    quick = compare(old, session.network)
    assert {change["name"] for change in quick} >= {"Munich gas", "Berlin load"}

    def everything(_: Any, new: Any, type_: Any, names: Any) -> set[str]:
        return set(grid.inputs(new, type_).index)

    monkeypatch.setattr(proposal, "differing", everything)
    assert compare(old, session.network) == quick


def test_what_only_one_of_both_networks_has_is_a_change(session: Session) -> None:
    old = copy_network(session.network)
    generators, loads = session.network.c.generators, old.c.loads
    # A column can be missing in one, and so can a table of time series.
    old.c.generators.static = old.c.generators.static.drop(columns="marginal_cost")
    series = session.network.c.loads.dynamic["p_set"]
    assert not series.empty
    del loads.dynamic["p_set"]
    found = {
        (change["type"], change["name"]): [v["attribute"] for v in change["values"]]
        for change in compare(old, session.network)
    }
    costly = generators.static.index[generators.static.marginal_cost != 0]
    assert {("Generator", name): ["marginal_cost"] for name in costly}.items() <= (
        found.items()
    )
    assert {("Load", name): ["p_set"] for name in series.columns}.items() <= (
        found.items()
    )


def test_a_proposal_says_what_stands_out(agent: Any, call: Any) -> None:
    call(
        "create_components",
        components=[
            {
                "type": "Generator",
                "name": "old",
                "values": {"bus": "Berlin", "carrier": "wind"},
            }
        ],
    )
    agent(
        "create_components",
        components=[
            {
                "type": "Generator",
                "name": "new",
                "values": {"bus": "Berlin", "carrier": "wind"},
            }
        ],
    )
    [found] = agent("propose_changes", title="A wind farm")["findings"]
    assert found.startswith("new has no profile")
    assert call("get_proposal")["findings"] == [found]


def proposed(session: Session) -> dict[str, str]:
    assert session.proposal is not None
    return {change["name"]: change["kind"] for change in session.proposal.changes}


def test_single_changes_can_be_left_out(
    agent: Any, call: Any, session: Session
) -> None:
    before = session.network.generators.loc["Hamburg wind"].copy()
    profile = session.network.generators_t.p_max_pu["Hamburg wind"].copy()
    agent("create_components", components=[BREMEN, WIND])
    agent("update_components", **edit("Berlin lignite", p_nom=1))
    agent("update_components", **edit("Hamburg wind", p_nom=2, p_max_pu=0.5))
    agent("delete_components", components=[{"type": "Bus", "name": "Munich"}])
    agent("propose_changes", title="Many things")

    def leave_out(type_: str, name: str) -> None:
        call("discard_proposal", components=[{"type": type_, "name": name}])

    leave_out("Generator", "Hamburg wind")
    assert session.proposal is not None
    draft = session.proposal.network
    assert draft.generators.loc["Hamburg wind"].equals(before)
    assert draft.generators_t.p_max_pu["Hamburg wind"].equals(profile)
    # What is at a bus goes with it, and the bus comes back with what is at it.
    leave_out("Bus", "Bremen")
    assert not {"Bremen", "Wind"} & set(proposed(session))
    leave_out("Generator", "Munich gas")
    assert "Munich" not in proposed(session)
    assert proposed(session)["Munich solar"] == "removed"
    with pytest.raises(ActionError, match="does not change"):
        leave_out("Generator", "Hamburg wind")

    # It stays like that when the human changes the network below.
    call("update_components", **edit("Cologne lignite", p_nom=3))
    assert "Hamburg wind" not in proposed(session)
    assert "Munich" not in proposed(session)
    assert proposed(session)["Berlin lignite"] == "changed"

    call("apply_proposal", version=session.proposal.state_id)
    generators = session.network.generators
    assert generators.p_nom["Berlin lignite"] == 1
    assert generators.p_nom["Hamburg wind"] == before.p_nom
    assert "Munich gas" in generators.index
    assert "Munich solar" not in generators.index
    assert session.decision is not None
    assert "Generator 'Hamburg wind'" in session.decision.left_out
    call("undo")
    assert "Munich solar" in session.network.generators.index


def test_leaving_out_all_ends_the_proposal(
    agent: Any, call: Any, session: Session
) -> None:
    agent("update_components", **edit("Berlin lignite", p_nom=1))
    ref = {"type": "Generator", "name": "Berlin lignite"}
    call("discard_proposal", components=[ref])
    assert session.proposal is None


def test_a_change_can_be_left_out_with_scenarios(
    agent: Any, call: Any, session: Session
) -> None:
    call("set_scenarios", weights={"low": 0.5, "high": 0.5})
    agent("update_components", scenario="high", **edit("Berlin lignite", p_nom=1))
    agent("create_components", components=[BREMEN, WIND])
    ref = {"type": "Generator", "name": "Berlin lignite"}
    call("discard_proposal", components=[ref])
    assert set(proposed(session)) == {"Bremen", "Wind"}
    assert session.proposal is not None
    index = session.proposal.network.generators.index
    assert index.names == session.network.generators.index.names
    assert ("high", "Berlin lignite") in index


def test_what_cannot_be_left_out_alone_is_refused(
    agent: Any, call: Any, session: Session
) -> None:
    gas = {"type": "Generator", "name": "Munich gas"}
    lignite = {"type": "Generator", "name": "Berlin lignite"}
    agent("update_components", components=[gas | {"new_name": "MG"}])
    agent("update_components", **edit("Berlin lignite", p_nom=1))
    for name in ("Munich gas", "MG"):
        with pytest.raises(ActionError, match="new name 'MG'"):
            call("discard_proposal", components=[gas | {"name": name}])
    call("discard_proposal", components=[lignite])
    assert [c["name"] for c in call("get_proposal")["changes"]] == ["MG", "Munich gas"]

    agent("set_scenarios", weights={"low": 0.5, "high": 0.5})
    agent("update_components", **edit("Berlin lignite", p_nom=2))
    draft = session.proposal and session.proposal.network
    with pytest.raises(ActionError, match="scenarios as well"):
        call("discard_proposal", components=[lignite])
    assert draft is not None
    assert draft.generators.p_nom.xs("Berlin lignite", level="name").eq(2).all()


def test_what_was_left_out_with_something_stays_out(
    agent: Any, call: Any, session: Session
) -> None:
    agent("create_components", components=[BREMEN])
    agent("create_components", components=[WIND])
    agent("update_components", **edit("Berlin lignite", p_nom=1))
    bremen = {"type": "Bus", "name": "Bremen"}
    call("discard_proposal", components=[bremen])
    call("create_components", components=[BREMEN])
    assert [c["name"] for c in call("get_proposal")["changes"]] == ["Berlin lignite"]
    assert session.proposal
    wind = f"Generator '{WIND['name']}'"
    assert wind in session.proposal.left_out

    # What the agent takes back itself is no wish of the human.
    agent(
        "discard_proposal",
        components=[{**bremen, "type": "Generator", "name": "Berlin lignite"}],
    )
    assert session.proposal is None
    assert session.decision and "Berlin lignite" not in str(session.decision.left_out)


def test_a_restored_component_has_labels_that_exist(agent: Any, call: Any) -> None:
    munich = {"type": "Bus", "name": "Munich"}
    call("edit_group", name="country", labels={"DE": {}})
    call("assign_group", group="country", label="DE", components=[munich])
    agent("edit_group", name="country", rename={"DE": "GER"})
    agent("edit_group", name="zone", labels={"north": {}})
    berlin = {"type": "Bus", "name": "Berlin"}
    agent("assign_group", group="zone", label="north", components=[berlin])
    agent("update_components", components=[munich | {"values": {"v_nom": 1.0}}])
    call("discard_proposal", components=[munich])
    version = call("get_state")["proposal"]["version"]
    call("apply_proposal", version=version)
    bus = call.session.network.buses.loc["Munich"]
    assert (bus.country, bus.zone) == ("GER", "")
    assert bus.v_nom != 1


def test_a_swapped_or_removed_label_is_not_restored(agent: Any, call: Any) -> None:
    buses = [{"type": "Bus", "name": name} for name in ("Munich", "Berlin")]
    call("edit_group", name="country", labels={"DE": {}, "FR": {}, "CH": {}})
    call("assign_group", group="country", label="DE", components=buses[:1])
    call("assign_group", group="country", label="CH", components=buses[1:])
    agent("edit_group", name="country", rename={"DE": "FR", "FR": "DE"})
    agent("edit_group", name="country", remove=["CH"])
    changed = [bus | {"values": {"v_nom": 1.0}} for bus in buses]
    agent("update_components", components=changed)
    call("discard_proposal", components=buses)
    draft = call.session.proposal.network
    assert list(draft.buses.country[["Munich", "Berlin"]]) == ["FR", ""]


def test_changes_are_left_out_after_a_link_with_a_third_bus(
    agent: Any, call: Any
) -> None:
    ends = {"bus0": "Munich", "bus1": "Berlin"}
    links = [{"type": "Link", "name": name} for name in ("L1", "L2", "L3")]
    call(
        "create_components",
        components=[link | {"values": ends | {"p_nom": 5}} for link in links[:2]],
    )
    agent("update_components", components=[links[0] | {"values": {"p_nom": 1}}])
    agent("delete_components", components=[links[1]])
    three = ends | {"bus2": "Cologne", "efficiency2": 0.4}
    agent("create_components", components=[links[2] | {"values": three}])
    call("discard_proposal", components=links[:2])
    table = call.session.proposal.network.links
    for name in ("L1", "L2"):
        row = table.loc[name]
        assert (row.p_nom, row.bus2, row.efficiency2, row.delay2) == (5, "", 1, 0)
    assert proposed(call.session) == {"L3": "added"}


def test_a_carrier_goes_with_what_is_left_out(agent: Any, call: Any) -> None:
    gas = {"type": "Generator", "name": "Munich gas"}
    solar = {"type": "Generator", "name": "Munich solar"}
    fusion = {"type": "Carrier", "name": "fusion"}
    renamed = {"type": "Carrier", "name": "gas", "new_name": "methane"}
    agent("update_components", components=[renamed])
    agent("update_components", components=[gas | {"values": {"p_nom": 1}}])
    agent("create_components", components=[fusion])
    agent("update_components", components=[solar | {"values": {"carrier": "fusion"}}])
    call("discard_proposal", components=[gas])
    draft = call.session.proposal.network
    assert draft.generators.carrier["Munich gas"] == "methane"
    call("discard_proposal", components=[fusion])
    assert draft.generators.carrier["Munich solar"] == "solar"
    assert "fusion" not in draft.carriers.index
