"""Statistics of several networks side by side."""

from typing import Any

import pytest

from gridduet.core.grid import ActionError
from gridduet.features.results.report.actions import tell_report

HOURS = 3
COAL_COST = {"type": "Generator", "name": "old", "values": {"marginal_cost": 21}}


def solve(call: Any) -> None:
    call("optimize")
    call.wait_for_run()
    assert call.session.run.status == "solved"


@pytest.fixture
def both(call: Any) -> tuple[Any, int, int]:
    """Demand is 5 MW. In "Base" coal serves it for 20, in "Exit" gas for 50."""
    base = call("new_network", hours=HOURS)["id"]
    call("rename_network", network=base, name="Base")
    bus = {"bus": "b"}
    call(
        "create_components",
        components=[
            {"type": "Carrier", "name": "coal"},
            {"type": "Bus", "name": "b"},
            {"type": "Load", "name": "l", "values": {**bus, "p_set": 5}},
            {
                "type": "Generator",
                "name": "old",
                "values": {**bus, "carrier": "coal", "p_nom": 10, "marginal_cost": 20},
            },
        ],
    )
    solve(call)
    exit_ = call("duplicate_network", name="Exit")["id"]
    call.confirm(
        call("delete_components", components=[{"type": "Generator", "name": "old"}])
    )
    call(
        "create_components",
        components=[
            {
                "type": "Carrier",
                "name": "gas",
                "values": {"color": "#123456", "nice_name": "Fossil gas"},
            },
            {
                "type": "Generator",
                "name": "new",
                "values": {**bus, "carrier": "gas", "p_nom": 10, "marginal_cost": 50},
            },
        ],
    )
    solve(call)
    return call, base, exit_


def read(found: Any) -> dict[tuple[str, str], Any]:
    return {(g["label"], g["case"]): g["total"] for g in found["groups"]}


def test_networks_stand_side_by_side(both: Any) -> None:
    call, base, exit_ = both
    call("show_cases", networks=[base, exit_])
    found = call("get_analysis", metric="supply")
    assert found["cases"] == ["Base", "Exit"]
    assert found["totals"] == pytest.approx([15, 15])
    values = read(found)
    assert values["coal", "Base"] == pytest.approx(15)
    assert values["coal", "Exit"] is None
    # The shown network does not know this carrier, but the other one does.
    assert values["Fossil gas", "Exit"] == pytest.approx(15)
    colors = {g["label"]: g["color"] for g in found["groups"]}
    assert colors["Fossil gas"] == "#123456"
    assert found["notes"] == []


def test_the_first_network_is_the_reference(both: Any) -> None:
    call, base, exit_ = both
    call("show_cases", networks=[base, exit_], difference="network")
    found = call("get_analysis", metric="operating_cost")
    assert (found["relative_to"], found["cases"]) == ("Base", ["Exit"])
    assert found["total"] == pytest.approx(15 * 50 - 15 * 20)
    assert read(found) == {
        ("coal", ""): pytest.approx(-300),
        ("Fossil gas", ""): pytest.approx(750),
    }
    over_time = call("get_analysis_over_time", metric="supply")
    values = {part["label"]: part["values"] for part in over_time["parts"]}
    assert values["coal"] == pytest.approx([-5] * HOURS)


def test_grouped_by_network_all_of_them_show(both: Any) -> None:
    call, *_ = both
    found = call("get_analysis", metric="supply", group_by="network")
    assert [g["label"] for g in found["groups"]] == ["Exit", "Base"]
    choices = call("get_analysis_choices")["groupings"]
    assert "network" in {g["key"] for g in choices if g["is_case"]}


def test_a_network_without_results_is_named(both: Any) -> None:
    call, base, _ = both
    empty = call("new_network")["id"]
    call("rename_network", network=empty, name="Empty")
    call("show_cases", networks=[base, empty])
    found = call("get_analysis", metric="supply")
    assert found["cases"] == [""]
    assert found["notes"] == ["'Empty' has no results yet"]
    cases = {"networks": [empty]}
    with pytest.raises(ActionError, match="no results"):
        call("get_analysis", metric="supply", cases=cases)
    found = call("get_analysis", metric="demand", cases={"networks": [base, empty]})
    assert found["cases"] == ["Base", "Empty"]


def test_another_run_does_not_change_the_kept_one(both: Any) -> None:
    call, _, exit_ = both
    kept = call("duplicate_network", name="Before", last_run=True)["id"]
    cost = {"type": "Generator", "name": "new", "values": {"marginal_cost": 80}}
    call("update_components", components=[cost])
    solve(call)
    call("show_cases", networks=[kept, exit_], difference="network")
    found = call("get_analysis", metric="operating_cost")
    assert found["total"] == pytest.approx(15 * 30)


def test_a_network_without_scenarios_stands_for_itself(both: Any) -> None:
    call, base, exit_ = both
    call("set_scenarios", weights={"calm": 0.5, "peak": 0.5})
    demand = {"type": "Load", "name": "l", "values": {"p_set": 8}}
    call("update_components", components=[demand], scenario="peak")
    solve(call)
    call("show_cases", networks=[base, exit_], scenarios=["calm", "peak"])
    found = call("get_analysis", metric="supply")
    assert found["cases"] == ["Base", "Exit, calm", "Exit, peak"]
    assert found["totals"] == pytest.approx([15, 15, 24])
    call("show_cases", difference="network")
    found = call("get_analysis", metric="supply")
    assert found["cases"] == ["calm", "peak"]
    assert found["totals"] == pytest.approx([0, 9], abs=1e-6)
    # The other way round there are two of them to subtract, and no one says which.
    call("show_cases", networks=[exit_, base], difference="network", reference=exit_)
    for name in ("get_analysis", "get_analysis_over_time"):
        with pytest.raises(ActionError, match="no single case to subtract from Base"):
            call(name, metric="supply")
    # In any order, the difference between scenarios is that of the network with some.
    call("show_cases", networks=[base, exit_], difference="scenario")
    assert call("get_analysis", metric="supply")["totals"] == pytest.approx([9])
    call("get_analysis_over_time", metric="supply")
    call("show_cases", networks=[exit_, base], difference="scenario")
    found = call("get_analysis", metric="supply")
    assert found["cases"] == ["Exit, peak"]
    assert found["totals"] == pytest.approx([9])
    assert found["notes"] == [
        "Left out, because there is no single case to subtract: Base"
    ]


def test_a_missing_scenario_is_named(both: Any) -> None:
    call, _, exit_ = both
    call("set_scenarios", weights={"calm": 0.5, "peak": 0.5})
    call("show_cases", networks=[exit_])
    other = call("duplicate_network", name="Other")["id"]
    call("new_network", hours=HOURS)
    call("set_scenarios", weights={"wet": 0.5, "dry": 0.5})
    third = call("get_state")["network"]["id"]
    cases = {"networks": [other, third], "scenarios": ["calm"]}
    found = call("get_analysis", metric="demand", cases=cases)
    assert found["notes"] == ["'New network' has no scenario 'calm'"]


def test_groups_have_other_members_in_each_network(both: Any) -> None:
    call, base, exit_ = both
    call("show_cases", networks=[base, exit_])
    carriers = [{"group": "carrier", "label": name} for name in ("coal", "gas")]
    chosen = [{"type": "Generator", "name": "old"}]
    found = call("get_analysis", metric="supply", components=chosen, in_groups=carriers)
    assert found["totals"] == pytest.approx([15, 15])
    behind = call(
        "find_result_components",
        metric="supply",
        groups={"network": [str(exit_)], "carrier": ["gas"]},
    )
    assert behind == [{"type": "Generator", "name": "new"}]


def test_a_group_has_no_members_that_left_it(both: Any) -> None:
    call, base, _ = both
    call("show_cases", networks=[base])
    switched = call("duplicate_network", name="Switched")["id"]
    change = {"type": "Generator", "name": "old", "values": {"carrier": "gas"}}
    call("update_components", components=[change])
    call("show_cases", networks=[base, switched], difference="network")
    question = {
        "metric": "installed_capacity",
        "components": [{"type": "Generator", "name": "old"}],
    }
    groups = [{"group": "carrier", "label": "coal"}]
    found = call("get_analysis", **question, in_groups=groups)
    assert found["totals"] == pytest.approx([-10])
    # Picked on its own, it is the same component in both.
    assert call("get_analysis", **question)["totals"] == pytest.approx([0])


def test_the_first_wanted_scenario_is_the_reference(both: Any) -> None:
    call, base, _ = both
    call("show_cases", networks=[base])
    ids = []
    for names in (["y", "z"], ["x", "y"]):
        ids.append(call("duplicate_network", name=" and ".join(names))["id"])
        call("set_scenarios", weights=dict.fromkeys(names, 0.5))
        demand = {"type": "Load", "name": "l", "values": {"p_set": 9}}
        call("update_components", components=[demand], scenario="y")
        call("show_cases", networks=[base])
    cases = {"networks": ids, "scenarios": ["x", "y"], "difference": "scenario"}
    found = call("get_analysis", metric="demand", cases=cases)
    assert found["relative_to"] == "x"
    assert found["totals"] == pytest.approx([4 * HOURS])
    assert "Left out" in found["notes"][-1]


def test_a_filter_for_composites_can_find_none(both: Any) -> None:
    call, base, _ = both
    other = call("new_network", template="example")["id"]
    solve(call)
    found = call(
        "get_analysis",
        metric="supply",
        where={"composite": ["Hamburg storage"]},
        cases={"networks": [base, other]},
    )
    assert found["totals"][0] is None
    assert found["totals"][1] > 0


def test_each_network_brings_the_composites_of_a_type(call: Any) -> None:
    def add(name: str, bus: str) -> None:
        values = {"bus": bus, "min_hours": 20}
        call("edit_composite", type="hydrogen_storage", name=name, values=values)

    first = call("new_network", template="example")["id"]
    second = call("duplicate_network", name="More")["id"]
    add("South", "Munich")
    call("show_cases", networks=[first])
    found = call(
        "get_analysis",
        metric="installed_cost",
        group_by="composite",
        components=[{"type": "Composite", "name": "Hamburg storage"}],
        in_groups=[{"group": "composite_type", "label": "hydrogen_storage"}],
        cases={"networks": [first, second]},
    )
    behind = call(
        "find_result_components",
        metric="installed_cost",
        components=[{"type": "Composite", "name": "Hamburg storage"}],
        in_groups=[{"group": "composite_type", "label": "hydrogen_storage"}],
        cases={"networks": [first, second]},
    )
    assert len(found["cases"]) == 2
    assert {"South tank", "Hamburg storage tank"} <= {ref["name"] for ref in behind}


def test_all_periods_beside_a_network_without_any_say_so(both: Any) -> None:
    call, base, _ = both
    call("show_cases", networks=[base])
    planned = call("duplicate_network", name="Planned")["id"]
    call("set_investment_periods", years=[2030, 2040], last_period_years=20)
    cases = {"networks": [base, planned], "total": True, "difference": "network"}
    found = call("get_analysis", metric="demand", cases=cases)
    assert found["totals"] == pytest.approx([15 * 30 - 15])
    assert found["notes"] == [
        "The networks cover different numbers of years (Base: 1, Planned: 30)"
    ]


def test_other_hours_are_said_and_do_not_meet_over_time(both: Any) -> None:
    call, base, _ = both
    longer = call("new_network", hours=5)["id"]
    call("rename_network", network=longer, name="Longer")
    call(
        "create_components",
        components=[
            {"type": "Bus", "name": "b"},
            {"type": "Load", "name": "l", "values": {"bus": "b", "p_set": 5}},
        ],
    )
    cases = {"networks": [base, longer]}
    found = call("get_analysis", metric="demand", cases=cases)
    assert found["totals"] == pytest.approx([15, 25])
    assert found["notes"] == [
        "The networks cover different numbers of hours (Base: 3, Longer: 5)"
    ]
    with pytest.raises(ActionError, match="cannot be compared over time"):
        call("get_analysis_over_time", metric="demand", cases=cases)
    sorted_ = call("get_analysis_over_time", metric="demand", cases=cases, sort=True)
    assert [part["mean"] for part in sorted_["parts"]] == pytest.approx([5, 5])


def test_a_report_stays_with_its_network(both: Any) -> None:
    call, base, exit_ = both
    call("start_report", template="empty")
    chart = {"kind": "chart", "metric": "supply"}
    for block in [
        chart | {"cases": {"networks": [base, exit_]}},
        chart | {"group_by": "network"},
    ]:
        added = call("edit_report", add=[block])["blocks"][-1]
        assert len(added["kept_chart"]["networks"]) == 2
    call("show_cases", networks=[base])
    assert call("get_report") is None


def change_cost(call: Any, name: str, cost: float) -> None:
    values = {"marginal_cost": cost}
    call(
        "update_components",
        components=[{"type": "Generator", "name": name, "values": values}],
    )


def test_a_copy_is_compared_with_its_original(both: Any) -> None:
    call, base, exit_ = both
    # The copy is shown, and still its original is what the others are compared with.
    found = call("show_cases", networks=[exit_, base], difference="network")
    assert found["cases"]["reference"] == base
    data = call("get_analysis", metric="total_cost", group_by="network")
    assert data["relative_to"] == "Base"
    assert data["groups"][0]["total"] == pytest.approx(HOURS * 5 * 30)

    found = call("show_cases", reference=exit_, difference="network")
    assert found["cases"]["reference"] == exit_
    data = call("get_analysis", metric="total_cost", group_by="network")
    assert data["relative_to"] == "Exit"
    assert data["groups"][0]["total"] == pytest.approx(-HOURS * 5 * 30)
    # It stays with another choice, as far as it is a part of that.
    assert call("show_cases", networks=[base, exit_])["cases"]["reference"] == exit_
    assert call("show_cases", networks=[base])["cases"]["reference"] is None
    with pytest.raises(ActionError, match="one of the compared"):
        call("show_cases", networks=[base], reference=exit_)


def test_the_run_before_stays_to_compare(both: Any) -> None:
    call, _, exit_ = both
    # The first run of the copy has replaced the results that it was copied with.
    before = call("get_statistics")["previous"]
    assert before["total_cost"] == pytest.approx(HOURS * 5 * 20)
    change_cost(call, "new", 80)
    solve(call)
    found = call("get_statistics")
    assert found["hours"] == HOURS
    assert found["total_cost"] == pytest.approx(HOURS * 5 * 80)
    before = found["previous"]
    assert before["total_cost"] == pytest.approx(HOURS * 5 * 50)
    assert before["demand"] == found["demand"] == [{"unit": "MWh", "amount": 15}]
    assert before["prices"][0]["price"] == pytest.approx(50)
    assert before["kept_as"] is None

    kept = call("duplicate_network", previous_run=True)
    assert kept["name"].startswith("Exit, run at ") and kept["status"] == "solved"
    assert call("get_statistics")["previous"]["kept_as"] == kept["id"]
    with pytest.raises(ActionError, match="has these results already"):
        call("duplicate_network", previous_run=True)
    cases = call("show_cases", networks=[exit_, kept["id"]])["cases"]
    assert cases["reference"] == kept["id"]
    call("show_cases", networks=[kept["id"]])
    [plant] = call("get_components", type="Generator")["items"]
    assert plant["values"]["marginal_cost"] == 50
    assert call("get_statistics")["total_cost"] == pytest.approx(HOURS * 5 * 50)


def test_no_change_since_a_run_about_something_else(both: Any) -> None:
    call, *_ = both
    call("create_components", components=[{"type": "Bus", "name": "c"}])
    solve(call)
    where = [{"type": "Bus", "name": "c"}]
    assert call("get_statistics", components=where)["previous"] is None
    for hour in ("00", "02"):
        only = {"first": f"2030-01-01T{hour}:00", "last": f"2030-01-01T{hour}:00"}
        call("set_optimization_settings", snapshots=only)
        solve(call)
        # Also one hour and another one are not the same.
        assert call("get_statistics")["previous"] is None


def test_technologies_have_one_order_in_all_networks(both: Any) -> None:
    call, base, exit_ = both
    call("show_cases", networks=[base])
    call(
        "create_components",
        components=[
            {
                "type": "Generator",
                "name": "small",
                "values": {
                    "bus": "b",
                    "carrier": "gas",
                    "p_nom": 1,
                    "marginal_cost": 1,
                },
            }
        ],
    )
    solve(call)
    # Coal gives more here, but gas gives the most in the other network.
    order = [area["carrier"] for area in call("get_dispatch")["supply"]]
    call.confirm(call("close_network", network=exit_))
    alone = [area["carrier"] for area in call("get_dispatch")["supply"]]
    assert order == ["gas", "coal"]
    assert alone == ["coal", "gas"]


def test_the_currency_is_a_name_that_the_file_keeps(both: Any) -> None:
    call, *_ = both
    assert call("get_state")["currency"] is None
    call("set_currency", currency=" EUR ")
    assert call("get_state")["currency"] == "EUR"
    assert call("get_statistics")["outdated"] is False
    call("save_network", path="money.nc")
    call("new_network")
    assert call("get_state")["currency"] is None
    call("load_network", path="money.nc")
    assert call("get_state")["currency"] == "EUR"
    call("set_currency", currency=None)
    assert call("get_state")["currency"] is None


def test_changes_are_told_from_the_reference_on(both: Any) -> None:
    call, base, exit_ = both
    change_cost(call, "new", 80)
    solve(call)
    kept = call("duplicate_network", previous_run=True)["id"]
    call("show_cases", networks=[exit_, kept], difference="network")
    found = call("explain_changes")
    assert (found["before"]["network"], found["after"]["network"]) == (kept, exit_)
    call("show_cases", networks=[exit_, base, kept], reference=kept)
    for id_ in (exit_, base):
        found = call("explain_changes", after={"network": id_})
        assert found["before"]["network"] == kept

    # Scenarios of one network are no matter of the reference.
    call("show_cases", networks=[exit_])
    call("set_scenarios", weights={"calm": 0.5, "peak": 0.5})
    solve(call)
    both_ways = {"scenarios": ["calm", "peak"], "difference": "scenario"}
    call("show_cases", networks=[base, exit_], reference=base, **both_ways)
    found = call("explain_changes")
    assert [found[side]["network"] for side in ("before", "after")] == [exit_, exit_]


def test_a_network_without_results_is_no_reference(both: Any) -> None:
    call, *_ = both
    plan = call("new_network", hours=HOURS)["id"]
    components = [
        {"type": "Bus", "name": "b"},
        {"type": "Load", "name": "l", "values": {"bus": "b", "p_set": 1}},
        {
            "type": "Generator",
            "name": "g",
            "values": {"bus": "b", "p_nom": 2, "marginal_cost": 1},
        },
    ]
    call("create_components", components=components)
    copies = []
    for _ in range(2):
        call("show_cases", networks=[plan])
        copies.append(call("duplicate_network")["id"])
        solve(call)
    compared = {"networks": [*copies, plan], "difference": "network"}
    assert call("show_cases", **compared)["cases"]["reference"] == copies[0]
    call("show_cases", **compared, reference=plan)
    data = call("get_analysis", metric="supply", group_by="network")
    assert any("is the reference instead" in note for note in data["notes"])


def test_the_same_run_again_has_a_new_time(both: Any) -> None:
    call, *_ = both
    document = call.session.document
    before, key = document.solved_at, document.run_key
    document.solved_at = None
    solve(call)
    assert document.solved_at is not None and document.solved_at >= before
    assert document.run_key == key


def test_money_has_the_currency_that_all_share(both: Any) -> None:
    call, base, exit_ = both
    call("set_currency", currency="EUR")
    assert call("get_analysis", metric="operating_cost")["currency"] == "EUR"
    asked = {"metric": "operating_cost", "cases": {"networks": [base, exit_]}}
    found = call("get_analysis", **asked)
    assert found["currency"] is None
    (note,) = found["notes"]
    assert note == "The networks are in different currencies (Base: not set, Exit: EUR)"
    assert not call("get_analysis", **asked | {"metric": "supply"})["notes"]
    call("show_cases", networks=[base])
    call("set_currency", currency="EUR")
    assert call("get_analysis", **asked)["currency"] == "EUR"


def test_the_reference_must_be_among_the_networks(both: Any) -> None:
    call, base, exit_ = both
    cases = {"networks": [exit_], "difference": "network", "reference": base}
    with pytest.raises(ActionError, match="'Base' must be one of `networks`"):
        call("get_analysis", metric="supply", cases=cases)


def test_names_and_colours_leave_the_results_as_they_are(both: Any) -> None:
    call, base, _ = both
    look = {"nice_name": "Hard coal", "color": "#000000"}
    call(
        "update_components",
        components=[{"type": "Carrier", "name": "coal", "values": look}],
    )
    assert not call.session.results_outdated
    # The shown network names the technologies of the others, too.
    found = call("get_analysis", metric="supply", cases={"networks": [base]})
    assert [(g["label"], g["color"]) for g in found["groups"]] == [
        ("Hard coal", "#000000")
    ]
    assert call.session.solved.carriers.nice_name["coal"] == "Hard coal"
    many = {"type": "Carrier", "change": "set", "names": ["coal"]}
    call("change_many", attribute="color", value="#111111", **many)
    assert not call.session.results_outdated
    call("change_many", attribute="co2_emissions", value=1.0, **many)
    assert call.session.results_outdated


def test_a_report_of_another_network_is_found(both: Any) -> None:
    call, base, _ = both
    call("start_report", title="Leaving coal")
    call("show_cases", networks=[base])
    with pytest.raises(ActionError, match=r"but 'Exit' \(network \d+\) has one"):
        call("export_report")
    assert "'Exit'" in tell_report(call.session, call("get_report"))["note"]


def test_closing_the_reference_leaves_the_others(both: Any) -> None:
    call, base, exit_ = both
    third = call("duplicate_network", name="Third")["id"]
    solve(call)
    chosen = {"networks": [base, exit_, third], "difference": "network"}
    call("show_cases", reference=base, **chosen)
    call.confirm(call("close_network", network=base))
    found = call("get_analysis", metric="supply")
    assert (found["relative_to"], found["cases"]) == ("Exit", ["Third"])


def test_a_group_of_the_shown_network_is_enough_for_all(both: Any) -> None:
    call, base, exit_ = both
    # One with the technology of the other network, under another name.
    coal = {"bus": "b", "carrier": "coal", "p_nom": 1, "marginal_cost": 90}
    plant = {"type": "Generator", "name": "spare", "values": coal}
    call("create_components", components=[plant])
    solve(call)
    call("edit_group", name="fuel", labels={"solid": {"color": "#111111"}, "fluid": {}})
    for name, label in (("spare", "solid"), ("new", "fluid")):
        of = [{"type": "Generator", "name": name}]
        call("assign_group", group="fuel", components=of, label=label)
    ask = {"metric": "supply", "cases": {"networks": [exit_, base]}}
    found = call("get_analysis", group_by="fuel", **ask)
    totals = {(g["key"], g["case"]): g["total"] for g in found["groups"]}
    assert totals["fluid", "Exit"] == totals["solid", "Base"] == 5 * HOURS
    assert any("'Base' has no group 'fuel'" in note for note in found["notes"])
    assert not call("get_analysis", group_by="carrier", **ask)["notes"]
    where = {"fuel": ["solid"]}
    found = call("get_analysis", group_by="name", where=where, **ask)["groups"]
    totals = {(g["key"], g["case"]): g["total"] for g in found}
    assert totals["old", "Base"] == 5 * HOURS
    assert ("new", "Exit") not in totals
    refs = [{"group": "fuel", "label": "solid"}]
    chosen = call("get_analysis", group_by="name", in_groups=refs, **ask)["groups"]
    assert "old" in {group["key"] for group in chosen}
    # The other network stays as it is.
    call("show_cases", networks=[base])
    assert "fuel" not in {group["name"] for group in call("get_groups")["groups"]}


def test_places_of_the_shown_network_need_the_same_names(both: Any) -> None:
    call, base, exit_ = both
    call("edit_group", name="country", labels={"DE": {}})
    bus = [{"type": "Bus", "name": "b"}]
    call("assign_group", group="country", components=bus, label="DE")
    call("show_cases", networks=[base])
    elsewhere = {"type": "Bus", "name": "far", "values": {"carrier": "AC"}}
    plant = {"bus": "far", "carrier": "coal", "p_nom": 10}
    load = {"bus": "far", "p_set": 1}
    call(
        "create_components",
        components=[
            elsewhere,
            {"type": "Generator", "name": "there", "values": plant},
            {"type": "Load", "name": "need", "values": load},
        ],
    )
    solve(call)
    call("show_cases", networks=[exit_])
    ask = {"metric": "supply", "group_by": "country"}
    found = call("get_analysis", cases={"networks": [exit_, base]}, **ask)
    totals = {(g["key"], g["case"]): g["total"] for g in found["groups"]}
    assert totals["DE", "Base"] == 5 * HOURS
    assert totals["", "Base"] == HOURS


def test_what_is_new_in_another_network_has_the_label_of_its_bus(both: Any) -> None:
    call, base, _ = both
    call("show_cases", networks=[base])
    heat = {"type": "Bus", "name": "h", "values": {"carrier": "heat"}}
    call("create_components", components=[heat])
    home = call("duplicate_network", name="Home")["id"]
    call("show_cases", networks=[base])
    boiler = {"bus": "h", "carrier": "gas", "p_nom": 9}
    nuclear = {"bus": "b", "carrier": "nuclear", "p_nom": 2}
    call(
        "create_components",
        components=[
            {"type": "Generator", "name": "boiler", "values": boiler},
            {"type": "Generator", "name": "nuclear", "values": nuclear},
            {"type": "Load", "name": "warm", "values": {"bus": "h", "p_set": 2}},
        ],
    )
    solve(call)
    call("show_cases", networks=[home])
    solve(call)
    sectors = {"power": ["AC"], "heat": ["heat"]}
    call("edit_group", name="sector", energy_carriers=sectors)
    ask = {"metric": "supply", "group_by": "sector", "cases": {"networks": [base]}}
    found = call("get_analysis", **ask)["groups"]
    assert {g["key"]: g["total"] for g in found} == {
        "power": 5 * HOURS,
        "heat": 2 * HOURS,
    }
    # One label is enough, and buses with other names have it, too.
    call("edit_group", name="warm", energy_carriers={"yes": ["heat"]})
    call("show_cases", networks=[base])
    village = {"bus": "village"}
    call(
        "create_components",
        components=[
            {"type": "Bus", "name": "village", "values": {"carrier": "heat"}},
            {"type": "Load", "name": "homes", "values": village | {"p_set": 1}},
            {"type": "Generator", "name": "stove", "values": village | {"p_nom": 9}},
        ],
    )
    solve(call)
    call("show_cases", networks=[home])
    found = call("get_analysis", **ask | {"group_by": "warm"})["groups"]
    totals = {g["key"]: g["total"] for g in found}
    assert totals == {"yes": 3 * HOURS, "": 5 * HOURS}


def test_a_network_with_scenarios_lends_its_groups(both: Any) -> None:
    call, base, exit_ = both
    call("set_scenarios", weights={"calm": 0.5, "peak": 0.5})
    solve(call)
    call("edit_group", name="fuel", technologies={"fluid": ["gas"]})
    cases = {"networks": [exit_, base]}
    ask = {"metric": "supply", "group_by": "fuel", "cases": cases}
    found = call("get_analysis", **ask)["groups"]
    totals = {(g["key"], g["case"]): g["total"] for g in found}
    assert totals["fluid", "Exit, calm"] == totals["", "Base"] == 5 * HOURS


def test_a_label_or_column_of_its_own_counts_first(both: Any) -> None:
    call, base, exit_ = both
    call("show_cases", networks=[base])
    call("update_components", components=[COAL_COST])
    call("edit_group", name="fuel", labels={"mine": {}})
    old = [{"type": "Generator", "name": "old"}]
    call("assign_group", group="fuel", components=old, label="mine")
    call("show_cases", networks=[exit_])
    call("edit_group", name="fuel", labels={"theirs": {}})
    new = [{"type": "Generator", "name": "new"}]
    call("assign_group", group="fuel", components=new, label="theirs")
    # The results of the other one are older than its group.
    with pytest.raises(ActionError, match="with the next optimization"):
        call(
            "get_analysis",
            metric="supply",
            group_by="fuel",
            cases={"networks": [exit_, base]},
        )


def test_a_copy_has_the_same_with_a_lent_group(call: Any) -> None:
    home = call.session.document.id
    solve(call)
    copy = call("duplicate_network", name="Copy")["id"]
    solve(call)
    call("show_cases", networks=[home])
    call("edit_group", name="land", labels={"A": {}, "B": {}})
    north = [{"type": "Bus", "name": name} for name in ("Hamburg", "Berlin")]
    call("assign_group", group="land", components=north, label="A")
    south = [{"type": "Bus", "name": "Munich"}]
    call("assign_group", group="land", components=south, label="B")
    asked: list[dict[str, Any]] = [
        {"group_by": "land"},
        {"group_by": "carrier", "where": {"land": ["A"]}},
        {
            "group_by": "name",
            "components": [],
            "in_groups": [{"group": "land", "label": "A"}],
        },
    ]
    for ask in asked:
        for metric in ("supply", "withdrawal", "capacity"):
            cases = {"networks": [home, copy]}
            found = call("get_analysis", metric=metric, cases=cases, **ask)
            totals: dict[str, list[float]] = {}
            for each in found["groups"]:
                totals.setdefault(each["key"], []).append(each["total"])
            assert totals
            for own, lent in totals.values():
                assert own == pytest.approx(lent)
