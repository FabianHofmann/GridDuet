from pathlib import Path
from typing import Any

import pandas as pd
import pypsa
import pytest

from gridduet.core import settings
from gridduet.core.grid import ActionError
from gridduet.core.session import Session

NOON = "2030-06-01T12:00:00"


def solve(call: Any, session: Session) -> pypsa.Network:
    call("optimize")
    call.wait_for_run()
    assert session.run and session.run.status == "solved", session.run
    assert session.results is not None
    return session.results


def test_the_defaults_are_those_of_pypsa(call: Any, session: Session) -> None:
    n = session.network.copy()
    n.optimize(log_to_console=False)
    solve(call, session)
    assert call("get_optimization_settings")["changed"] == []
    assert session.solved is not None
    assert session.solved.objective == pytest.approx(n.objective)
    assert settings.META not in session.network.meta


def test_only_some_snapshots(call: Any, session: Session) -> None:
    given = {"first": "2030-06-01T12:00", "last": "2030-06-01"}
    found = call("set_optimization_settings", snapshots=given)
    # A day is all of its hours, and an end that is that of all is not kept.
    assert found["settings"]["snapshots"] == {"first": NOON}
    assert found["optimized"] == 12
    n = solve(call, session)
    direct = session.network.copy()
    direct.optimize(snapshots=direct.snapshots[12:], log_to_console=False)
    assert session.solved is not None
    assert session.solved.objective == pytest.approx(direct.objective)
    # All views show only these, but no snapshot of the network is lost.
    assert list(n.snapshots) == list(session.network.snapshots[12:])
    assert call("get_state")["results"]["snapshots"]["count"] == 12
    tables = call("get_results")["tables"]
    rows = next(t["rows"] for t in tables if t["type"] == "Generator")
    demand = session.network.loads_t.p_set.sum(axis=1)
    made = sum(row["energy"] for row in rows)
    assert demand.iloc[12:].sum() * 0.99 <= made < demand.sum()
    assert call("get_setup_summary")["snapshots"]["count"] == 12
    call("save_network", path="part.nc")
    call("load_network", path="part.nc")
    assert len(session.network.snapshots) == 24
    assert session.results is not None and len(session.results.snapshots) == 12


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ({"snapshots": {"first": "2031-01-01"}}, "no snapshots at"),
        (
            {"snapshots": {"first": NOON, "last": "2030-06-01T03:00"}},
            "before the first",
        ),
        ({"snapshots": {"first": "soon"}}, "is no time"),
        ({"snapshots": {"begin": NOON}}, "begin"),
        ({"transmission_losses": {"mode": "tangents", "atol": 1}}, "do not belong"),
        ({"transmission_losses": {"mode": "tangents", "segments": 0}}, "at least 1"),
        ({"transmission_losses": {"mode": "secants", "rtol": 0}}, "more than 0"),
        ({"committable_big_m": -1}, "greater than 0"),
        ({"extra_functionality": "import os"}, "extra_functionality"),
    ],
)
def test_wrong_settings_are_refused(
    call: Any, session: Session, given: Any, message: str
) -> None:
    with pytest.raises(ActionError, match=message):
        call("set_optimization_settings", actor="agent", **given)
    assert call("get_optimization_settings")["changed"] == []


@pytest.mark.parametrize(
    "losses",
    [{"mode": "secants"}, {"mode": "secants", "atol": 0.5}, {"mode": "tangents"}],
)
def test_lines_lose_energy(call: Any, session: Session, losses: Any) -> None:
    call("set_optimization_settings", transmission_losses=losses)
    n = solve(call, session)
    assert (n.lines_t.p0 + n.lines_t.p1).sum().sum() > 1


def test_the_other_arguments_reach_pypsa(call: Any, session: Session) -> None:
    given = {
        "linearized_unit_commitment": True,
        "committable_big_m": 5000.0,
        "include_objective_constant": False,
        "objective_scaling": 0.01,
        "cycle_basis_method": "paton",
        "assign_all_duals": True,
        "consistency_check": False,
    }
    assert set(call("set_optimization_settings", **given)["changed"]) == set(given)
    n = session.network
    assert settings.arguments(n) == given | {
        "snapshots": None,
        "transmission_losses": False,
    }
    series = solve(call, session).c.generators.dynamic
    assert any(k.startswith("mu_") and len(v.columns) for k, v in series.items())
    # What is left out stays, and reset takes back all.
    call("set_optimization_settings", objective_scaling=1)
    assert "objective_scaling" not in settings.changed(session.network)
    assert "cycle_basis_method" in settings.changed(session.network)
    call("set_optimization_settings", reset=True)
    assert settings.changed(session.network) == {}


def test_settings_are_inputs(call: Any, session: Session) -> None:
    solve(call, session)
    call("set_optimization_settings", objective_scaling=0.1)
    assert call("get_results")["outdated"]
    call("undo")
    assert not call("get_results")["outdated"]
    call("redo")
    call("save_network", path="mine.nc")
    call("load_network", path="mine.nc")
    assert settings.changed(session.network) == {"objective_scaling": 0.1}


def test_the_agent_proposes_settings(call: Any, session: Session) -> None:
    session.preview = True
    call("set_optimization_settings", actor="agent", snapshots={"last": NOON})
    assert settings.changed(session.network) == {}
    assert call("get_optimization_settings", actor="agent")["optimized"] == 13
    assert session.proposal
    (text,) = session.proposal.info()["parts"]
    assert text == f"Snapshots to optimize: to {NOON}, instead of all"
    call("apply_proposal", version=session.proposal.state_id)
    assert settings.changed(session.network) == {"snapshots": {"last": NOON}}


def test_a_proposed_step_follows_the_human(call: Any, session: Session) -> None:
    call("set_optimization_settings", snapshots={"first": NOON})
    session.preview = True
    last = {"last": "2030-06-01T18:00"}
    call("set_optimization_settings", actor="agent", snapshots=last)
    assert session.proposal
    (step,) = session.proposal.info()["steps"]
    assert f"from {NOON} to" in step
    call("set_optimization_settings", reset=True)
    (step,) = session.proposal.info()["steps"]
    assert step == "Snapshots to optimize: to 2030-06-01T18:00:00"


def test_another_network_can_have_other_settings(call: Any, session: Session) -> None:
    solve(call, session)
    first = session.document.id
    call("duplicate_network")
    second = session.document.id
    losses = {"mode": "secants"}
    call(
        "set_optimization_settings",
        snapshots={"last": NOON},
        transmission_losses=losses,
    )
    solve(call, session)
    found = call(
        "explain_changes", before={"network": first}, after={"network": second}
    )
    inputs = next(t for t in found["topics"] if t["topic"] == "inputs")["findings"]
    texts = [each["text"] for each in inputs]
    assert any("Transmission losses: secants" in text for text in texts)
    # The same hours have the same demand.
    assert not any("p_set" in text or "load" in text.lower() for text in texts)


def test_each_period_has_the_chosen_snapshots(call: Any, session: Session) -> None:
    call("set_investment_periods", years=[2030, 2040])
    found = call("set_optimization_settings", snapshots={"first": NOON})
    assert found["snapshots"]["count"] == 24 and found["optimized"] == 24
    n = solve(call, session)
    assert len(n.snapshots) == 12
    call("show_cases", periods=[2040])
    assert session.results is not None and len(session.results.snapshots) == 12


def test_each_scenario_has_the_chosen_snapshots(call: Any, session: Session) -> None:
    call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    call("set_optimization_settings", snapshots={"first": NOON})
    assert len(solve(call, session).snapshots) == 12


@pytest.mark.parametrize(
    "given",
    [{"transmission_losses": {"mode": "tangents"}}, {"assign_all_duals": True}],
)
def test_results_without_a_default_in_scenarios(
    call: Any, session: Session, given: Any
) -> None:
    call("set_scenarios", weights={"calm": 0.5, "windy": 0.5})
    call("set_optimization_settings", **given)
    solve(call, session)
    call("save_network", path="both.nc")
    call("load_network", path="both.nc")
    assert session.results is not None


def test_what_is_left_out_stays(call: Any, session: Session) -> None:
    def change(**given: Any) -> Any:
        return call("set_optimization_settings", **given)["settings"]

    change(snapshots={"first": NOON})
    both = {"first": NOON, "last": "2030-06-01T18:00:00"}
    assert change(snapshots={"last": both["last"]})["snapshots"] == both
    assert change(snapshots={"first": None})["snapshots"] == {"last": both["last"]}
    summary = session.undo_steps[-1].summary
    assert summary == "Snapshots to optimize: to 2030-06-01T18:00:00"
    assert change(reset=True, snapshots={"first": NOON})["snapshots"] == {"first": NOON}
    change(transmission_losses={"mode": "secants", "atol": 2})
    found = change(transmission_losses={"mode": "secants", "rtol": 0.2})
    assert found["transmission_losses"] == {"mode": "secants", "atol": 2, "rtol": 0.2}
    found = change(transmission_losses={"mode": "secants", "atol": None})
    assert found["transmission_losses"] == {"mode": "secants", "rtol": 0.2}
    found = change(transmission_losses={"mode": "tangents", "segments": None})
    assert found["transmission_losses"] == {"mode": "tangents", "segments": 3}


def test_an_explanation_mentions_losses(call: Any, session: Session) -> None:
    call("set_optimization_settings", transmission_losses={"mode": "secants"})
    solve(call, session)
    for moment in ({}, {"snapshot": 3}):
        findings = call("explain_result", **moment)["price"]["findings"]
        assert any("transmission losses" in each["text"] for each in findings)


def test_snapshots_that_are_not_in_order(call: Any, session: Session) -> None:
    times = pd.DatetimeIndex(["2030-01-02", "2030-01-01", "2030-01-03"])
    with pytest.raises(ActionError, match="order of time"):
        settings.fit(pypsa.Network(snapshots=times), {"first": "2030-01-02"})


def test_the_agent_shows_each_part(call: Any, session: Session) -> None:
    def part(**given: Any) -> Any:
        return call("show_optimization", **given)["arguments"]["part"]

    assert part() == "settings"
    assert part(kind="variables") == part(search="ramp") == "formulation"
    assert part(part="formulation") == "formulation"


def test_snapshots_without_a_time(call: Any, session: Session) -> None:
    n = pypsa.Network(snapshots=pd.Index(["a", "b", "c"]))
    assert settings.fit(n, {"first": "b", "last": "c"}) == {"first": "b"}
    with pytest.raises(ActionError, match="no snapshot 'd'"):
        settings.fit(n, {"first": "d"})


def test_a_file_with_wrong_settings_opens(call: Any, session: Session) -> None:
    n = session.network.copy()
    n.meta = {
        settings.META: {
            "snapshots": {"first": "2050-01-01"},
            "objective_scaling": "big",
            "extra_functionality": "x",
        }
    }
    n.optimize(log_to_console=False)
    n.export_to_netcdf(Path(session.workspace) / "odd.nc")
    call("load_network", path="odd.nc")
    found = call("get_optimization_settings")
    assert found["changed"] == ["snapshots"]
    assert "no snapshots at" in found["problem"]
    assert call("get_state")["results"]["snapshots"]["count"] == 24
    with pytest.raises(ActionError, match="no snapshots at"):
        call("optimize")
