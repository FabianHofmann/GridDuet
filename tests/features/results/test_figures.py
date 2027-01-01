"""What the figures of papers need: relations, filters that leave out, and maps."""

from typing import Any

import pandas as pd
import pypsa
import pytest

from gridduet.core.grid import ActionError
from gridduet.core.session import Session


@pytest.fixture
def solved(call: Any, session: Session) -> Any:
    """100 MWh in B come from A: 60 over a line, and 40 as hydrogen in a pipe that has
    a second link for the other direction, as in PyPSA-Eur."""
    n = pypsa.Network(snapshots=pd.date_range("2030-01-01", periods=10, freq="h"))
    for name, x in {"A": 5, "B": 10}.items():
        n.add("Bus", name, carrier="AC", x=x, y=50)
        n.add("Bus", f"{name} H2", carrier="H2", x=x, y=50)
    n.add("Carrier", ["wind", "sun", "pipe"])
    n.add("Load", "town", bus="B", p_set=6.0)
    n.add("Load", "plant", bus="B H2", p_set=4.0)
    n.add("Generator", "wind", bus="A", carrier="wind", p_nom=20, marginal_cost=10)
    n.add("Generator", "sun", bus="A H2", carrier="sun", p_nom=20, marginal_cost=5)
    n.add("Line", "wire", bus0="A", bus1="B", x=0.1, s_nom=8.0, length=100.0)
    n.add("Store", "tank", bus="B H2", carrier="tank", e_nom=192.0)
    ends = {"bus0": "A H2", "bus1": "B H2"}
    pipe = {"carrier": "pipe", "p_nom": 50.0}
    n.add("Link", "pipe", **ends, **pipe, length=200.0, reversed=False)
    back = {"bus0": "B H2", "bus1": "A H2"}
    n.add("Link", "pipe-reversed", **back, **pipe, length=200.0, reversed=True)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    return call


def totals(found: Any) -> dict[str, float]:
    return {group["key"]: group["total"] for group in found["groups"]}


def test_a_filter_can_leave_out(solved: Any) -> None:
    supply = {"metric": "supply", "group_by": "carrier"}
    rest = {"not carrier": ["wind"], "type": ["Generator"]}
    assert set(totals(solved("get_analysis", **supply, where=rest))) == {"sun"}
    with pytest.raises(ActionError, match="Cannot group"):
        solved("get_analysis", **supply, where={"not colour": ["red"]})
    both = {"carrier": ["wind"], "not carrier": ["sun"]}
    with pytest.raises(ActionError, match="not both"):
        solved("show_statistics", **supply, where=both)


def test_values_in_relation(solved: Any) -> None:
    cost = {"metric": "total_cost", "group_by": "carrier"}
    share = solved("get_analysis", **cost, per="total")
    assert share["unit"] == "%"
    # 60 MWh for 10 and 40 MWh for 5.
    assert totals(share) == pytest.approx({"wind": 75, "sun": 25})
    each = solved("get_analysis", **cost, per="demand")
    assert each["unit"] == "per MWh of demand"
    assert each["total"] == pytest.approx(8)
    hydrogen = {"bus_carrier": ["H2"]}
    tank = solved(
        "get_analysis", metric="storage_capacity", where=hydrogen, per="demand"
    )
    # 192 MWh for 4 MW.
    assert (tank["unit"], tank["total"]) == ("days of demand", pytest.approx(2))
    # Both sides of a balance are shares of what is supplied.
    balance = solved("get_analysis", metric="energy_balance", per="total")
    parts = [value for group in balance["groups"] for value in group["values"]]
    assert sum(value for value in parts if value and value > 0) == pytest.approx(100)
    for wrong, reason in (
        ({"metric": "price", "per": "total"}, "only for sums"),
        ({"metric": "capacity", "per": "demand"}, "energy, storage and money"),
        ({"metric": "total_cost", "per": "reference"}, "difference"),
    ):
        with pytest.raises(ActionError, match=reason):
            solved("get_analysis", **wrong)
    with pytest.raises(ActionError, match="over time"):
        solved("show_statistics", metric="supply", chart="time", per="total")


def test_a_pipe_for_both_directions_counts_once(solved: Any) -> None:
    size = solved("get_analysis", metric="grid_size", group_by="type")
    assert size["unit"] == "MW km"
    assert totals(size) == pytest.approx({"Line": 800, "Link": 10_000})
    assert solved("get_analysis", metric="grid_added")["groups"] == []


def test_lines_of_a_map(solved: Any) -> None:
    asked = {"metric": "net_balance", "group_by": "bus"}

    def lines(what: str, kind: str) -> Any:
        where = {"bus_carrier": [kind]}
        found = solved("get_analysis", **asked, where=where, lines=what)
        return found["map_lines"]

    power = lines("flow", "AC")
    [wire] = power["lines"]
    assert (power["unit"], wire["value"]) == ("MWh", pytest.approx(60))
    assert (wire["start"], wire["end"]) == ([5, 50], [10, 50])
    assert "A → B" in wire["label"]
    [pipe] = lines("flow", "H2")["lines"]
    assert pipe["value"] == pytest.approx(40)
    [pipe] = lines("capacity", "H2")["lines"]
    assert pipe["value"] == 50
    assert solved("get_analysis", **asked)["map_lines"] is None
    with pytest.raises(ActionError, match="only for map"):
        solved("show_statistics", metric="supply", lines="flow")


def test_more_or_fewer_parts(solved: Any) -> None:
    asked = {"metric": "supply", "group_by": "type", "split_by": "name"}
    found = solved("get_analysis", **asked, most_parts=1)
    assert len(found["parts"]) == 2
    assert found["parts"][-1]["label"] == "Other"


def test_maps_in_a_report(solved: Any, session: Session) -> None:
    flows = {"kind": "chart", "metric": "net_balance", "chart": "map", "lines": "flow"}

    def add(**block: Any) -> Any:
        return solved("edit_report", add=[block])["blocks"][-1]

    add(id="own", width="half", **flows)
    # An older version leaves out a block that has a field which it does not know.
    add(id="plain", kind="text", text="Hello")
    stored = session.notes["report"]["blocks"]
    assert stored[0]["width"] == "half"
    assert not {"width", "per", "most", "lines"} & stored[1].keys()

    price = {"kind": "chart", "metric": "price", "chart": "map"}
    with pytest.raises(ActionError, match="Name one"):
        add(**price)
    add(id="price", **price, where={"bus_carrier": ["H2"]})
    solved("show_report_block", id="price", in_analyze=True)
    chart = session.view_requests[-2]["arguments"]
    assert chart["where"] == {"bus_carrier": ["H2"]}
    with pytest.raises(ActionError, match="whole `width`"):
        add(kind="section", title="Results", width="half")


def test_other_networks_on_a_map(solved: Any, session: Session) -> None:
    base = session.document.id
    other = solved("duplicate_network", name="Dear")["id"]
    wind = {"type": "Generator", "name": "wind", "values": {"marginal_cost": 20.0}}
    solved("update_components", components=[wind])
    solved("optimize")
    solved.wait_for_run()
    both = {"networks": [other, base], "difference": "network", "reference": base}
    cost = {"metric": "total_cost", "cases": both}
    found = solved("get_analysis", **cost, group_by="carrier", per="reference")
    # 600 more than 800.
    assert found["total"] == pytest.approx(75)

    chart = {"kind": "chart", "chart": "map", **cost}
    alone = {"networks": [base]}
    blocks = [{**chart, "id": "more"}, {**chart, "id": "base", "cases": alone}]
    solved("edit_report", add=blocks)
    numbers = solved("get_report", numbers_of="more")["numbers"]["analysis"]
    assert numbers["total"] == pytest.approx(600)
    numbers = solved("get_report", numbers_of="base")["numbers"]["analysis"]
    assert numbers["total"] == pytest.approx(800)
    solved("edit_report", renew=["base"])
    with pytest.raises(ActionError, match="Go there"):
        solved("show_report_block", id="base", in_analyze=True)
    several = {**chart, "cases": {"networks": [other, base]}}
    with pytest.raises(ActionError, match="room for one case"):
        solved("edit_report", add=[several])


def test_what_cancels_out_has_no_shares(solved: Any) -> None:
    for metric in ("revenue", "net_balance"):
        with pytest.raises(ActionError, match="cancels out"):
            solved("get_analysis", metric=metric, per="total")
    # The demand is that of the network, also of a part without any.
    wind = [{"type": "Generator", "name": "wind"}]
    cost = {"metric": "total_cost", "per": "demand"}
    assert solved("get_analysis", **cost, components=wind)["total"] == pytest.approx(6)


def test_days_of_demand_of_networks_with_other_hours(
    solved: Any, session: Session
) -> None:
    networks = [session.document.id]
    longer = solved("duplicate_network", name="Longer")["id"]
    networks.append(longer)
    n = session.network
    n.snapshot_weightings.loc[:] = 3.0
    session.replace_network(n.copy(), None)
    networks[-1] = session.document.id
    solved("optimize")
    solved.wait_for_run()
    asked = {"metric": "storage_capacity", "where": {"bus_carrier": ["H2"]}}
    cases = {"networks": networks}
    found = solved("get_analysis", **asked, per="demand", cases=cases)
    assert found["totals"] == pytest.approx([2, 2])


def test_a_difference_has_the_places_of_both(solved: Any, session: Session) -> None:
    base = session.document.id
    solved("duplicate_network", name="Larger")
    parts = [
        {"type": "Bus", "name": "C", "values": {"x": 15.0, "y": 50.0}},
        {"type": "Load", "name": "village", "values": {"bus": "C", "p_set": 1.0}},
        {
            "type": "Line",
            "name": "new",
            "values": {"bus0": "B", "bus1": "C", "x": 0.1, "s_nom": 5.0},
        },
    ]
    solved("create_components", components=parts)
    solved("optimize")
    solved.wait_for_run()
    networks = [base, session.document.id]
    cases = {"networks": networks, "difference": "network", "reference": base}
    found = solved(
        "get_analysis",
        metric="withdrawal",
        group_by="bus",
        cases=cases,
        lines="flow",
        where={"bus_carrier": ["AC"]},
    )
    places = {group["key"]: group["place"] for group in found["groups"]}
    assert places["C"] == [15, 50]
    lines = {line["label"].split(",")[0]: line for line in found["map_lines"]["lines"]}
    assert lines["B → C"]["value"] == pytest.approx(10)


@pytest.fixture
def expanded(call: Any, session: Session) -> Any:
    """Two pipes from A to B, one of them converted, and plants of each origin."""
    n = pypsa.Network()
    for name, x in {"a": 5, "b": 10}.items():
        n.add("Bus", name, carrier="AC", x=x, y=50)
        n.add("Bus", f"{name} H2", carrier="H2", x=x, y=50)
    n.add("Carrier", ["new pipe", "converted pipe"], color=["#112233", "#445566"])
    n.add("Load", "plant", bus="b H2", p_set=20.0)
    size = {"p_nom_extendable": True, "capital_cost": 1.0}
    ends = {"bus0": "a H2", "bus1": "b H2"}
    n.add("Link", "new", **ends, carrier="new pipe", **size)
    n.add("Link", "converted", **ends, carrier="converted pipe", p_nom=8.0)
    n.add("Link", "unused", bus0="a", bus1="b H2", carrier="none", p_nom=0.0)
    cell = {"bus0": "a", "bus1": "a H2", "carrier": "electrolysis"}
    n.add("Link", "larger", **cell, p_nom=5.0, **size)
    n.add("Link", "same", **cell, p_nom=5.0)
    n.add("Generator", "wind", bus="a", carrier="wind", p_nom=1000.0)
    n.add("Store", "tank", bus="b H2", carrier="tank", e_nom=40.0, e_cyclic=True)
    session.replace_network(n, None)
    call("optimize")
    call.wait_for_run()
    return call


def test_new_or_existing_is_a_group(expanded: Any) -> None:
    by = {"group_by": "new_or_existing"}
    links = {"where": {"type": ["Link"]}}
    found = expanded("get_analysis", metric="capacity", **by, **links)
    assert totals(found) == pytest.approx({"new": 12, "expanded": 15, "existing": 13})
    labels = [group["label"] for group in found["groups"]]
    assert labels == ["Expanded", "Existing", "New"]
    # It splits and filters like any other group, and finds the components.
    new = {"where": {"new_or_existing": ["new"]}}
    assert totals(expanded("get_analysis", metric="capacity", **new)) == (
        pytest.approx({"new pipe": 12})
    )
    behind = expanded("find_result_components", groups={"new_or_existing": ["new"]})
    assert behind == [{"type": "Link", "name": "new"}]
    # A load has no capacity that could be new.
    demand = expanded("get_analysis", metric="withdrawal", **by)
    assert totals(demand)[""] > 0
    # The inputs do not know what a run will build.
    choices = expanded("get_analysis_choices", source="inputs")
    assert "new_or_existing" not in {g["key"] for g in choices["groupings"]}


def test_lines_of_a_map_by_any_group(expanded: Any) -> None:
    asked = {
        "metric": "supply",
        "group_by": "bus",
        "where": {"bus_carrier": ["H2"]},
        "lines": "capacity",
    }

    def lines(by: str | None) -> Any:
        return expanded("get_analysis", **asked, lines_by=by)["map_lines"]

    [both] = lines(None)["lines"]
    assert both["value"] == pytest.approx(20)
    found = lines("carrier")
    assert found["by"] == "carrier"
    assert [kind["key"] for kind in found["kinds"]] == ["new pipe", "converted pipe"]
    assert {x["kind"]: (x["value"], x["color"]) for x in found["lines"]} == {
        "new pipe": (pytest.approx(12), "#112233"),
        "converted pipe": (8, "#445566"),
    }
    origins = {
        line["kind"]: line["value"] for line in lines("new_or_existing")["lines"]
    }
    assert origins == pytest.approx({"new": 12, "existing": 8})
    for wrong, reason in (
        ({"lines_by": "name"}, "no colours"),
        ({"lines_by": "planet"}, "Cannot group"),
        ({"lines": None, "lines_by": "carrier"}, "needs `lines`"),
    ):
        with pytest.raises(ActionError, match=reason):
            expanded("show_statistics", chart="map", **(asked | wrong))


def test_a_map_of_two_statistics(expanded: Any, session: Session) -> None:
    where = {"carrier": ["electrolysis", "tank"]}
    asked = {"metric": "capacity", "group_by": "bus", "where": where}
    found = expanded("get_analysis", **asked, second="storage_capacity")
    assert totals(found) == pytest.approx({"a": 20})
    assert totals(found["second"]) == pytest.approx({"b H2": 40})
    assert found["second"]["unit"] == "MWh"
    shown = {"chart": "map", "split_by": "new_or_existing", **asked}
    expanded("show_statistics", **shown, second="storage_capacity")
    assert session.view_requests[-1]["arguments"]["second"] == "storage_capacity"

    for wrong, reason in (
        ({"second": "capacity"}, "another"),
        ({"second": "price"}, "one half"),
        ({"second": "net_balance"}, "one half"),
        ({"second": "demand"}, "two of the inputs"),
        ({"second": "supply", "per": "total"}, "no `per`"),
        ({"second": "supply", "chart": "bars"}, "only for map"),
        ({"split_by": "period"}, "no part of a sum|Cannot|no period"),
    ):
        with pytest.raises(ActionError, match=reason):
            expanded("show_statistics", **(shown | wrong))

    # A report keeps all of it, and opens the same map in Analyze.
    block = {"id": "map", "kind": "chart", "lines": "capacity", "lines_by": "carrier"}
    expanded("edit_report", add=[{**block, **shown, "second": "storage_capacity"}])
    expanded("show_report_block", id="map", in_analyze=True)
    chart = session.view_requests[-2]["arguments"]
    wanted = {"second": "storage_capacity", "lines_by": "carrier"}
    assert chart.items() >= (wanted | {"split_by": "new_or_existing"}).items()


def test_lines_of_several_energy_carriers_stay_apart(expanded: Any) -> None:
    cable = {"bus0": "b", "bus1": "a", "p_nom": 8.0, "carrier": "cable"}
    parts = [
        {"type": "Link", "name": "cable", "values": cable},
        {"type": "Load", "name": "town", "values": {"bus": "a", "p_set": 1.0}},
    ]
    expanded("create_components", components=parts)
    expanded("optimize")
    expanded.wait_for_run()
    asked = {"metric": "supply", "group_by": "bus", "lines": "capacity"}
    found = expanded("get_analysis", **asked, lines_by="type")["map_lines"]
    assert {line["label"]: line["value"] for line in found["lines"]} == pytest.approx(
        {"a to b, Link, AC": 8, "a H2 to b H2, Link, H2": 20}
    )
    with pytest.raises(ActionError, match="only for statistics of the results"):
        inputs = {"metric": "installed_capacity", "chart": "map"}
        expanded("show_statistics", **inputs, lines="capacity")


def test_lines_between_two_labels_have_none(expanded: Any, session: Session) -> None:
    ends = {"a": "north", "b": "south"}
    session.network.buses["state"] = session.network.buses.index.str[0].map(ends)
    expanded("optimize")
    expanded.wait_for_run()
    asked = {"metric": "supply", "group_by": "state", "lines": "capacity"}
    found = expanded("get_analysis", **asked, lines_by="state")["map_lines"]
    [line] = found["lines"]
    assert line["label"] == "north to south, Between several"


def test_the_second_statistic_has_the_same_currency(expanded: Any) -> None:
    expanded("set_currency", currency="EUR")
    asked = {"metric": "capacity", "group_by": "bus", "second": "total_cost"}
    assert expanded("get_analysis", **asked)["second"]["currency"] == "EUR"


def test_a_group_of_the_user_can_be_called_the_same(
    expanded: Any, session: Session
) -> None:
    session.network.buses["new_or_existing"] = ["x", "x", "y", "y"]
    expanded("optimize")
    expanded.wait_for_run()
    found = expanded("get_analysis", metric="supply", group_by="new_or_existing")
    assert {group["label"] for group in found["groups"]} == {"x", "y"}
