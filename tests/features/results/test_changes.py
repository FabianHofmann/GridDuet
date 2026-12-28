"""What differs between two scenarios or periods."""

from typing import Any

import pandas as pd
import pytest

from gridduet.core.grid import ActionError
from gridduet.features.results.changes.changes import Side, of_periods, of_rules


@pytest.fixture
def two(call: Any) -> Any:
    """Two buses with a line. Cheap power is in the north, and demand in the south.

    The demand is 80 MW. The line carries 50 MW, or 100 MW in the scenario `more grid`.
    So the south needs 30 MW for 50 per MWh in one of them, and none in the other. The
    north has enough for 20.
    """
    call("new_network", hours=4)
    call(
        "create_components",
        components=[
            {"type": "Carrier", "name": "coal"},
            {"type": "Carrier", "name": "gas"},
            {"type": "Bus", "name": "north"},
            {"type": "Bus", "name": "south"},
            {"type": "Load", "name": "town", "values": {"bus": "south", "p_set": 80}},
            {
                "type": "Generator",
                "name": "cheap",
                "values": {
                    "bus": "north",
                    "carrier": "coal",
                    "p_nom": 200,
                    "marginal_cost": 20,
                },
            },
            {
                "type": "Generator",
                "name": "dear",
                "values": {
                    "bus": "south",
                    "carrier": "gas",
                    "p_nom": 90,
                    "marginal_cost": 50,
                },
            },
            {
                "type": "Line",
                "name": "wire",
                "values": {"bus0": "north", "bus1": "south", "x": 0.1, "s_nom": 50},
            },
        ],
    )
    call("set_scenarios", weights={"today": 0.5, "more grid": 0.5})
    wire = {"type": "Line", "name": "wire", "values": {"s_nom": 100}}
    call("update_components", components=[wire], scenario="more grid")
    return call


@pytest.fixture
def solved(two: Any) -> Any:
    two("optimize")
    two.wait_for_run()
    assert two.session.run.status == "solved"
    return two


def texts(found: Any) -> dict[str, list[str]]:
    return {
        each["topic"]: [one["text"] for one in each["findings"]]
        for each in found["topics"]
    }


FROM_TO = {"before": {"scenario": "today"}, "after": {"scenario": "more grid"}}


def test_changes_go_from_the_cause_to_its_effects(solved: Any) -> None:
    found = solved("explain_changes", **FROM_TO)
    said = texts(found)
    assert list(said) == ["inputs", "costs", "supply", "capacity", "prices", "grid"]
    assert said["inputs"] == ["s_nom of wire rises from 50 to 100 (+100 %)."]
    # 50 MW for 20 and 30 MW for 50, against 80 MW for 20, in 4 hours.
    assert said["costs"] == [
        "The total cost falls by 3,600 to 6,400 (-36 %).",
        "By technology: gas -6,000, coal +2,400.",
    ]
    assert "gas gives 120 MWh less, 0 MWh in all (-100 %)." in said["supply"]
    assert "coal gives 120 MWh more, 320 MWh in all (+60 %)." in said["supply"]
    assert said["capacity"] == [
        "The capacity of lines rises from 50 to 100 MW (+100 %)."
    ]
    assert said["prices"][0].startswith("The mean price in 2 AC buses falls by 15.00")
    assert "The change goes from -30.00 in south to 0.00 in north." in said["prices"]
    assert said["grid"] == ["wire is full in 0 % of the time, instead of 100 %."]


def test_the_other_way_round(solved: Any) -> None:
    after, before = FROM_TO["after"], FROM_TO["before"]
    found = solved("explain_changes", before=after, after=before)
    assert texts(found)["inputs"] == ["s_nom of wire falls from 100 to 50 (-50 %)."]
    assert (
        texts(found)["costs"][0] == "The total cost rises by 3,600 to 10,000 (+56 %)."
    )


def test_elements_have_both_values(solved: Any) -> None:
    found = solved("explain_changes", **FROM_TO)
    values = {x["name"]: (x["before"], x["after"]) for x in found["elements"]}
    assert values["south"] == pytest.approx((50, 20))
    assert values["north"] == pytest.approx((20, 20))
    assert values["wire"] == pytest.approx((1, 0.8))


def test_without_a_choice_it_takes_what_is_compared(solved: Any) -> None:
    def names(found: Any) -> list[str]:
        return [found["before"]["scenario"], found["after"]["scenario"]]

    # The network has them in this order.
    assert names(solved("explain_changes")) == ["more grid", "today"]
    solved("show_cases", scenarios=["today", "more grid"])
    assert names(solved("explain_changes")) == ["today", "more grid"]
    # With one of both, the other one is left.
    today = {"scenario": "today"}
    assert names(solved("explain_changes", before=today)) == ["today", "more grid"]
    assert names(solved("explain_changes", after=today)) == ["more grid", "today"]


def test_before_a_run_there_are_only_the_inputs(two: Any) -> None:
    found = two("explain_changes", **FROM_TO)
    assert list(texts(found)) == ["inputs"]
    assert not found["has_results"]
    assert found["note"].startswith("There are no results yet.")
    assert found["elements"] == []
    with pytest.raises(ActionError, match="no results"):
        two("show_changes", **FROM_TO)


def test_inputs_are_those_of_the_run(solved: Any) -> None:
    wire = {"type": "Line", "name": "wire", "values": {"s_nom": 70}}
    solved("update_components", components=[wire], scenario="more grid")
    found = solved("explain_changes", **FROM_TO)
    assert found["outdated"]
    assert texts(found)["inputs"] == ["s_nom of wire rises from 50 to 100 (+100 %)."]


def test_what_is_built_later_comes_in(two: Any) -> None:
    two(
        "set_investment_periods",
        years=[2030, 2040],
        last_period_years=10,
        discount_rate=0,
    )
    later = {"type": "Generator", "name": "cheap", "values": {"build_year": 2040}}
    two("update_components", components=[later])
    dear = {"type": "Generator", "name": "dear", "values": {"lifetime": 50}}
    two("update_components", components=[dear])
    two("optimize")
    two.wait_for_run()
    found = two("explain_changes", before={"period": 2030}, after={"period": 2040})
    assert found["before"]["scenario"] == found["after"]["scenario"]
    assert "cheap comes in." in texts(found)["inputs"]


def test_a_mean_is_no_case(solved: Any) -> None:
    solved("show_cases", expected=True)
    found = solved("explain_changes")
    assert found["before"]["scenario"] == "more grid"
    assert found["after"]["scenario"] == "today"


def test_small_numbers_keep_their_digits(two: Any) -> None:
    dear = {"type": "Generator", "name": "dear", "values": {"marginal_cost": 50.004}}
    two("update_components", components=[dear], scenario="more grid")
    said = texts(two("explain_changes", **FROM_TO))["inputs"]
    assert "marginal_cost of dear rises from 50 to 50.004." in said


def test_a_line_with_a_limit_over_time_is_full(two: Any) -> None:
    share = {"s_max_pu": [0.5, 0.5, 0.5, 0.6]}
    wire = {"type": "Line", "name": "wire", "values": share}
    two("update_components", components=[wire])
    two("optimize")
    two.wait_for_run()
    found = two("explain_changes", **FROM_TO)
    values = {x["name"]: (x["before"], x["after"]) for x in found["elements"]}
    assert values["wire"] == pytest.approx((0.525, 0.525))
    # It is full in both, so there is nothing to say.
    assert "grid" not in texts(found)


def test_a_limit_of_one_period_is_a_cause(two: Any) -> None:
    two(
        "set_investment_periods",
        years=[2030, 2040],
        last_period_years=10,
        discount_rate=0,
    )
    n = two.session.network
    before = Side(n.get_scenario("today"), 2030)
    after = Side(n.get_scenario("today"), 2040)
    for side in (before, after):
        side.n.add("GlobalConstraint", "co2", constant=30, investment_period=2040)
    said = [each["text"] for each in of_periods(before, after)]
    assert said == ["The limit co2 of 30 holds only in 2040."]


def test_a_later_line_has_no_use_before(two: Any) -> None:
    two(
        "set_investment_periods",
        years=[2030, 2040],
        last_period_years=10,
        discount_rate=0,
    )
    second = {
        "type": "Line",
        "name": "later",
        "values": {
            "bus0": "north",
            "bus1": "south",
            "x": 0.1,
            "s_nom": 50,
            "build_year": 2040,
        },
    }
    two("create_components", components=[second])
    two("optimize")
    two.wait_for_run()
    found = two("explain_changes", before={"period": 2030}, after={"period": 2040})
    assert "later" not in {x["name"] for x in found["elements"]}
    assert "later comes in." in texts(found)["inputs"]


def test_a_wrong_case_is_refused(solved: Any) -> None:
    with pytest.raises(ActionError, match="There is no case 'tomorrow'"):
        solved("explain_changes", before={"scenario": "tomorrow"})
    with pytest.raises(ActionError, match="Both cases are the same"):
        solved("explain_changes", before=FROM_TO["after"], after=FROM_TO["after"])


def test_one_case_has_nothing_to_compare(call: Any) -> None:
    call("new_network", hours=2)
    with pytest.raises(ActionError, match="only one case"):
        call("explain_changes")


def test_the_views_get_both_cases(solved: Any) -> None:
    asked = solved("show_changes", after=FROM_TO["after"])
    assert asked["arguments"]["before"]["scenario"] == "today"
    assert asked["arguments"]["draw"]
    assert solved("show_changes", draw=False)["arguments"] == {
        "before": None,
        "after": None,
        "draw": False,
    }


@pytest.fixture
def networks(call: Any) -> Any:
    """In "Exit", gas for 50 serves the 5 MW that coal serves for 20 in "Base"."""
    base = call("new_network", hours=3)["id"]
    call("rename_network", network=base, name="Base")
    values = {"bus": "b", "p_nom": 10}
    call(
        "create_components",
        components=[
            {"type": "Carrier", "name": "coal"},
            {"type": "Carrier", "name": "gas"},
            {"type": "Bus", "name": "b"},
            {"type": "Load", "name": "l", "values": {"bus": "b", "p_set": 5}},
            {
                "type": "Generator",
                "name": "old",
                "values": {**values, "carrier": "coal", "marginal_cost": 20},
            },
            {
                "type": "Generator",
                "name": "new",
                "values": {**values, "carrier": "gas", "marginal_cost": 50},
            },
        ],
    )
    call("optimize")
    call.wait_for_run()
    exit_ = call("duplicate_network", name="Exit")["id"]
    call.confirm(
        call("delete_components", components=[{"type": "Generator", "name": "old"}])
    )
    return call, base, exit_


def test_two_networks(networks: Any) -> None:
    call, base, exit_ = networks
    call("optimize")
    call.wait_for_run()
    found = call("explain_changes")
    assert [found["before"]["network"], found["after"]["network"]] == [base, exit_]
    said = texts(found)
    assert said["inputs"] == ["old is gone."]
    assert said["costs"][0] == "The total cost rises by 450 to 750 (+150 %)."
    assert "The mean price in b rises by 30.00 to 50.00 (+150 %)." in said["prices"]
    asked = call("show_changes", before={"network": exit_}, after={"network": base})
    assert asked["arguments"]["before"]["network"] == exit_


def test_a_network_without_results_has_only_its_inputs(networks: Any) -> None:
    call, base, _ = networks
    call("new_network", hours=3)
    empty = call.session.document.id
    found = call("explain_changes", before={"network": base}, after={"network": empty})
    assert not found["has_results"]
    assert "has no results yet" in found["note"]
    assert list(texts(found)) == ["inputs"]
    with pytest.raises(ActionError, match="no results"):
        call("show_changes", before={"network": base}, after={"network": empty})


def test_networks_go_before_scenarios(networks: Any) -> None:
    """The first two cases differ in one way only."""
    call, base, exit_ = networks
    for id_ in (exit_, base):
        call("show_cases", networks=[id_])
        call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    call("show_cases", networks=[base, exit_], scenarios=["calm", "windy"])

    def pair(**asked: Any) -> list[tuple[int, str]]:
        found = call("explain_changes", **asked)
        cases = found["before"], found["after"]
        return [(case["network"], case["scenario"]) for case in cases]

    # The results of these runs know no scenarios.
    assert pair() == [(base, None), (exit_, None)]
    for id_ in (base, exit_):
        call("show_cases", networks=[id_])
        call("optimize")
        call.wait_for_run()
    call("show_cases", networks=[base, exit_], scenarios=["calm", "windy"])
    assert pair() == [(base, "calm"), (exit_, "calm")]
    call(
        "show_cases",
        networks=[base, exit_],
        scenarios=["calm", "windy"],
        difference="scenario",
    )
    assert pair() == [(base, "calm"), (base, "windy")]


def one_bus(call: Any, name: str, unit: str, scale: float, carrier: str) -> int:
    """5 MW for 20 per MWh, written in any unit."""
    id_ = call("new_network", hours=4)["id"]
    call("rename_network", network=id_, name=name)
    call(
        "create_components",
        components=[
            {"type": "Carrier", "name": "coal"},
            {"type": "Carrier", "name": carrier},
            {"type": "Bus", "name": "b", "values": {"unit": unit, "carrier": carrier}},
            {
                "type": "Load",
                "name": "l",
                "values": {"bus": "b", "carrier": "demand", "p_set": 5 * scale},
            },
            {
                "type": "Generator",
                "name": "g",
                "values": {
                    "bus": "b",
                    "carrier": "coal",
                    "p_nom": 10 * scale,
                    "marginal_cost": 20 / scale,
                },
            },
        ],
    )
    call("optimize")
    call.wait_for_run()
    return int(id_)


@pytest.mark.parametrize(
    ("unit", "scale", "carrier"), [("kWh", 1000, "AC"), ("MWh", 1, "electricity")]
)
def test_the_same_in_other_words_has_no_effects(
    call: Any, unit: str, scale: float, carrier: str
) -> None:
    first = one_bus(call, "A", "MWh", 1, "AC")
    second = one_bus(call, "B", unit, scale, carrier)
    pair = {"before": {"network": first}, "after": {"network": second}}
    found = call("explain_changes", **pair)
    assert set(texts(found)) == {"inputs"}
    (bus,) = found["elements"]
    assert bus["before"] == pytest.approx(bus["after"])


def test_other_snapshots_are_a_cause(networks: Any) -> None:
    call = networks[0]
    n = call.session.document.network
    n.snapshots = n.snapshots + pd.DateOffset(years=1)
    call("optimize")
    call.wait_for_run()
    said = texts(call("explain_changes"))["inputs"]
    assert any(text.startswith("The snapshots are others: 3 from") for text in said)


def test_one_network_is_compared_in_the_same_scenario(networks: Any) -> None:
    call, base, exit_ = networks
    for id_ in (exit_, base):
        call("show_cases", networks=[id_])
        call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
        call("optimize")
        call.wait_for_run()
    call("show_cases", networks=[base], scenarios=["windy"])

    def pair(**asked: Any) -> list[tuple[int, str]]:
        found = call("explain_changes", **asked)
        cases = found["before"], found["after"]
        return [(case["network"], case["scenario"]) for case in cases]

    assert pair(after={"network": exit_}) == [(base, "windy"), (exit_, "windy")]
    assert pair(before={"network": exit_}) == [(exit_, "windy"), (base, "windy")]
    # A mean of all scenarios is no case, but the networks still are.
    call("show_cases", networks=[base, exit_], scenarios=[], expected=True)
    networks_only = pair()
    assert [id_ for id_, _ in networks_only] == [base, exit_]
    assert networks_only[0][1] == networks_only[1][1]


BUDGET = """
parameters:
  generators_budget:
    description: most energy
    dims: [generator]
    missing: absent
constraints:
  within:
    description: keep the budget
    dims: [scenario, generator]
    expression: sum(generators_p, over=snapshot) <= generators_budget
"""


def test_a_custom_constraint_is_a_cause(networks: Any) -> None:
    call, base, exit_ = networks
    pair = {"before": {"network": base}, "after": {"network": exit_}}
    call("set_override", name="budget", definition=BUDGET)
    call("set_override", name="budget", values={"generators_budget": {"new": 90}})
    found = call("explain_changes", **pair)
    assert found["outdated"]
    assert "Optimize again" in found["note"]
    call("optimize")
    call.wait_for_run()
    said = texts(call("explain_changes", **pair))["inputs"]
    assert "The custom constraint budget is new." in said
    assert not any("generators_budget" in text for text in said)
    # The same values, also if only one of both has scenarios.
    copy = call("duplicate_network", name="Copy")["id"]
    call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    n = call.session.document.inputs_of("calm", None)
    other = call.session.require_network(exit_).network
    assert of_rules(Side(n), Side(other)) == []
    assert of_rules(Side(other), Side(n)) == []
    # Another value is one.
    call("show_cases", networks=[copy])
    call("set_override", name="budget", values={"generators_budget": {"new": 3}})
    n = call.session.document.inputs_of("calm", None)
    said = [each["text"] for each in of_rules(Side(other), Side(n))]
    assert said == ["The values of generators_budget change."]
