"""Statistics of several scenarios and investment periods."""

from typing import Any

import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session

HOURS = 3


@pytest.fixture
def small(call: Any) -> Any:
    """Demand is 5 MW, or 12 MW in one scenario. 10 MW cost 20 per MWh, more cost 50.

    So in 3 hours, that is 15 MWh for 300, or 36 MWh for 900.
    """
    call("new_network", hours=HOURS)
    bus = {"bus": "b"}
    call(
        "create_components",
        components=[
            {"type": "Carrier", "name": "coal"},
            {"type": "Carrier", "name": "gas"},
            {"type": "Bus", "name": "b"},
            {"type": "Load", "name": "l", "values": {**bus, "p_set": 5}},
            {
                "type": "Generator",
                "name": "cheap",
                "values": {
                    **bus,
                    "carrier": "coal",
                    "p_nom": 10,
                    "marginal_cost": 20,
                },
            },
            {
                "type": "Generator",
                "name": "dear",
                "values": {**bus, "carrier": "gas", "p_nom": 90, "marginal_cost": 50},
            },
        ],
    )
    call("set_scenarios", weights={"calm": 0.75, "peak": 0.25})
    demand = {"type": "Load", "name": "l", "values": {"p_set": 12}}
    call("update_components", components=[demand], scenario="peak")
    call(
        "set_investment_periods",
        years=[2030, 2040],
        last_period_years=5,
        discount_rate=0.05,
    )
    call("optimize")
    call.wait_for_run()
    assert call.session.run.status == "solved"
    return call


def read(found: Any) -> dict[tuple[str, str], Any]:
    return {
        (group["label"], group["case"]): group["total"] for group in found["groups"]
    }


def test_each_case_has_its_own_values(small: Any) -> None:
    small("show_cases", scenarios=["calm", "peak"])
    found = small("get_analysis", metric="supply")
    assert found["cases"] == ["calm", "peak"]
    assert found["total"] is None
    assert found["totals"] == pytest.approx([15, 36])
    values = read(found)
    assert values["coal", "calm"] == pytest.approx(15)
    assert values["coal", "peak"] == pytest.approx(30)
    assert values["gas", "peak"] == pytest.approx(6)
    # Not there is not the same as zero.
    assert values["gas", "calm"] in (None, 0)


def test_one_case_needs_no_name(small: Any) -> None:
    found = small("get_analysis", metric="supply")
    assert found["cases"] == ["calm, 2030"]
    assert found["total"] == pytest.approx(15)
    assert {group["case"] for group in found["groups"]} == {""}


def test_expected_value_and_total_are_what_the_solver_minimizes(small: Any) -> None:
    found = small(
        "get_analysis",
        metric="operating_cost",
        cases={"expected": True, "total": True},
    )
    assert found["cases"] == ["Expected, All periods"]
    assert found["total"] == pytest.approx(found["objective"])


def test_energy_counts_the_years_of_a_period(small: Any) -> None:
    found = small(
        "get_analysis",
        metric="supply",
        cases={"scenarios": ["calm"], "periods": [2030, 2040], "total": True},
    )
    assert found["totals"] == pytest.approx([15, 15, 15 * 10 + 15 * 5])


def test_a_mean_is_weighted_by_what_it_divides_by(small: Any) -> None:
    """In the scenario with a high price, more is sold."""
    found = small(
        "get_analysis",
        metric="market_value",
        where={"carrier": ["coal"]},
        cases={"scenarios": ["calm", "peak"], "expected": True},
    )
    expected = (0.75 * 15 * 20 + 0.25 * 30 * 50) / (0.75 * 15 + 0.25 * 30)
    assert found["totals"] == pytest.approx([20, 50, expected])
    price = small("get_analysis", metric="price", cases={"expected": True})
    assert price["total"] == pytest.approx(0.75 * 20 + 0.25 * 50)


def test_differences_to_the_first_one(small: Any) -> None:
    cases = {
        "scenarios": ["calm", "peak"],
        "periods": [2030, 2040],
        "difference": "scenario",
    }
    found = small("get_analysis", metric="supply", cases=cases)
    assert found["relative_to"] == "calm"
    assert found["cases"] == ["2030", "2040"]
    values = read(found)
    assert values["coal", "2030"] == pytest.approx(15)
    assert values["gas", "2040"] == pytest.approx(6)
    # Nothing changes between the periods.
    cases["difference"] = "period"
    assert small("get_analysis", metric="supply", cases=cases)["groups"] == []


def test_scenarios_and_periods_as_groups(small: Any) -> None:
    found = small("get_analysis", metric="supply", group_by="scenario")
    assert read(found) == {
        ("calm", ""): pytest.approx(15),
        ("peak", ""): pytest.approx(36),
    }
    found = small(
        "get_analysis",
        metric="supply",
        group_by="period",
        split_by="carrier",
        cases={"scenarios": ["peak"], "expected": True},
    )
    assert read(found) == {
        ("2030", "peak"): pytest.approx(36),
        ("2030", "Expected"): pytest.approx(20.25),
        ("2040", "peak"): pytest.approx(36),
        ("2040", "Expected"): pytest.approx(20.25),
    }
    assert [part["label"] for part in found["parts"]] == ["coal", "gas"]
    assert [x["label"] for x in found["groups"]] == ["2030", "2030", "2040", "2040"]
    with pytest.raises(ActionError, match="no part of a sum"):
        small("get_analysis", metric="supply", split_by="scenario")


def test_what_does_not_add_up_over_periods(small: Any) -> None:
    cases = {"periods": [2030, 2040], "total": True}
    found = small("get_analysis", metric="capacity", cases=cases)
    assert found["cases"] == ["2030", "2040"]
    with pytest.raises(ActionError, match="does not add up"):
        small("get_analysis", metric="capacity", cases={"total": True})
    with pytest.raises(ActionError, match="no values over time"):
        small("get_analysis_over_time", metric="supply", cases={"total": True})


def test_over_time(small: Any) -> None:
    cases = {"scenarios": ["calm", "peak"], "expected": True}
    found = small("get_analysis_over_time", metric="supply", cases=cases)
    values = {(part["label"], part["case"]): part["values"] for part in found["parts"]}
    assert values["coal", "peak"] == pytest.approx([10] * HOURS)
    assert values["gas", "calm"] == pytest.approx([0] * HOURS)
    assert values["gas", "Expected"] == pytest.approx([0.5] * HOURS)
    found = small("get_analysis_over_time", metric="price", split_by="scenario")
    assert not found["is_sum"]
    assert [(part["label"], part["mean"]) for part in found["parts"]] == [
        ("calm", pytest.approx(20)),
        ("peak", pytest.approx(50)),
    ]


def test_inputs_need_no_run(small: Any) -> None:
    small("undo")
    found = small(
        "get_analysis", metric="demand", cases={"scenarios": ["calm", "peak"]}
    )
    assert found["totals"] == pytest.approx([15, 36])


def test_only_what_there_is_can_be_compared(small: Any) -> None:
    with pytest.raises(ActionError, match="no scenario 'storm'"):
        small("get_analysis", metric="supply", cases={"scenarios": ["storm"]})
    with pytest.raises(ActionError, match="no investment period 2050"):
        small("show_cases", periods=[2050])


def test_the_human_sees_what_the_agent_compares(small: Any, session: Session) -> None:
    small(
        "show_cases", scenarios=["peak", "calm"], expected=True, difference="scenario"
    )
    state = small("get_state")
    assert state["parts"]["scenario"] == "peak"
    assert state["results"]["cases"] == {
        "networks": [session.document.id],
        "runs": [],
        "scenarios": ["peak", "calm"],
        "expected": True,
        "periods": [2030],
        "total": False,
        "difference": "scenario",
        "reference": None,
    }
    small("show_statistics", metric="supply")
    # Only the periods change.
    small("show_cases", periods=[2040, 2030])
    assert small("get_state")["parts"]["cases"]["scenarios"] == ["peak", "calm"]
    assert session.period == 2040


def test_components_behind_a_scenario(small: Any) -> None:
    def names(**groups: Any) -> set[str]:
        found = small("find_result_components", metric="supply", groups=groups)
        return {ref["name"] for ref in found}

    assert "dear" in names(carrier=["gas"])
    assert "cheap" in names(scenario=["peak"])


def test_a_total_counts_what_only_one_case_has(small: Any) -> None:
    """The difference of a mean is not known then, but that of the total is."""
    new = {"type": "Generator", "name": "dear", "values": {"build_year": 2035}}
    small("update_components", components=[new])
    cases = {"periods": [2030, 2040]}
    values = small("get_analysis", metric="marginal_cost", cases=cases)
    assert values["totals"] == pytest.approx([20, 35])
    cases["difference"] = "period"
    found = small("get_analysis", metric="marginal_cost", cases=cases)
    assert found["totals"] == pytest.approx([15])
    assert read(found) == {("coal", ""): 0, ("gas", ""): None}


def test_the_expected_mean_leaves_out_what_is_not_there(small: Any) -> None:
    varies = {"type": "Generator", "name": "dear", "values": {"p_max_pu": 0.8}}
    small("update_components", components=[varies], scenario="peak")
    asked = {"metric": "availability", "cases": {"expected": True}}
    assert small("get_analysis", **asked)["total"] == pytest.approx(80)
    (part,) = small("get_analysis_over_time", **asked)["parts"]
    assert part["mean"] == pytest.approx(80)


def test_differences_between_groups(small: Any) -> None:
    small("show_cases", scenarios=["peak"])
    found = small(
        "get_analysis",
        metric="supply",
        group_by="scenario",
        cases={"difference": "scenario"},
    )
    assert found["relative_to"] == "peak"
    assert read(found) == {("calm", ""): pytest.approx(-21)}
    with pytest.raises(ActionError, match="at least two periods"):
        small("show_cases", difference="period")


def test_the_reference_is_what_all_views_show(small: Any) -> None:
    small("show_cases", scenarios=["calm", "peak"])
    for _ in range(3):
        small("undo")
    small("set_scenarios", weights={"other": 0.5, "peak": 0.5})
    parts = small("get_state")["parts"]
    assert parts["cases"]["scenarios"][0] == parts["scenario"] == "peak"


def test_many_scenarios(call: Any) -> None:
    """What shows one case works with any number of them."""
    call("new_network", template="example")
    names = [f"s{i:02}" for i in range(70)]
    call("set_scenarios", weights=dict.fromkeys(names, 1 / len(names)))
    with pytest.raises(ActionError, match="at most 60"):
        call("show_cases", scenarios=names)
    call("show_cases", scenarios=names[:30])
    assert call("get_analysis_choices", source="inputs")["metrics"]
    call("show_statistics", metric="demand", chart="map")
