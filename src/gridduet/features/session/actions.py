"""Look at the shared session, select in it and undo changes."""

import time
from collections.abc import Iterable
from typing import Annotated, Any, NotRequired, TypedDict

import pandas as pd
from pydantic import Field

from gridduet.core import grid, groups
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.document import UndoStep
from gridduet.core.grid import ActionError, Json
from gridduet.core.groups import require_label
from gridduet.core.proposal import LEAVE_OUT
from gridduet.core.refs import GroupRef, Ref, label
from gridduet.core.registry import action
from gridduet.core.runs import tell_run
from gridduet.core.selection import Mode, Selected, reverse
from gridduet.core.session import Session, SessionState

LONGEST_WAIT = 50
"""Seconds. Agents give up a call that takes longer than a minute."""


def busy_with(s: Session) -> set[str]:
    """The optimization and the presets that are not ready yet."""
    loads = {id_ for id_, each in s.downloads.items() if each["status"] != "failed"}
    is_running = s.run is not None and s.run.status in {"queued", "running"}
    return loads | ({"optimization"} if is_running else set())


def wait_for_run(s: Session, wait: int, **_: Any) -> None:
    """Until one of them is ready, so that the agent can go on with it."""
    end = time.monotonic() + min(wait, LONGEST_WAIT)
    before = busy_with(s)
    while before and before <= busy_with(s) and time.monotonic() < end:
        time.sleep(0.1)


MOST_NAMES = 25


def some(names: Iterable[Any]) -> list[str]:
    found = sorted({str(name) for name in names if not pd.isna(name) and name != ""})
    rest = len(found) - MOST_NAMES
    return found if rest <= 0 else [*found[:MOST_NAMES], f"… {rest} more"]


def what_to_choose_by(s: Session) -> Json:
    """The names that `where` needs, so that the agent need not look for them."""
    n = s.proposal.network if s.proposal else s.network
    carriers = {
        type_: some(grid.components(n, type_).static.carrier)
        for type_ in CATALOGUE
        if type_ != "Bus" and "carrier" in grid.components(n, type_).static
    }
    columns = {name: some(n.buses[name]) for name in groups.text_columns(n, "Bus")}
    return {"energy_carriers": some(n.buses.carrier)} | {
        "carriers": {type_: names for type_, names in carriers.items() if names},
        "bus_columns": columns,
        "groups": groups.custom(n),
    }


def tell_state(s: Session, state: Json) -> Json:
    """What an agent needs of it. The page also follows ids and requests in it."""
    told = {
        key: value
        for key, value in state.items()
        if key not in {"state_id", "notes_id", "view_requests", "parts"}
    }
    if not state["selected_groups"]:
        del told["selected_components"]
    hidden = {"saving", "saves_runs", "runs_to_save"}
    if state["network"]["runs_to_save"]:
        hidden = set()
    network = {k: v for k, v in state["network"].items() if k not in hidden}
    network["counts"] = {k: v for k, v in network["counts"].items() if v}
    told["network"] = network | what_to_choose_by(s)
    told["networks"] = [
        {k: v for k, v in each.items() if k not in {"state_id", "results_id"}}
        for each in state["networks"]
    ]
    if len(state["networks"]) == 1:
        del told["networks"]
    parts = {k: v for k, v in state["parts"].items() if k != "cases"}
    if any(parts.values()):
        told["parts"] = parts
    if state["results"]:
        repeated = {"id", "cases"}
        if state["results"]["snapshots"] == state["network"]["snapshots"]:
            repeated.add("snapshots")
        told["results"] = {
            k: v for k, v in state["results"].items() if k not in repeated
        }
    cases = {k: v for k, v in state["parts"]["cases"].items() if v}
    if any(not isinstance(v, list) or len(v) > 1 for v in cases.values()):
        told["cases"] = cases
    if run := state["optimization"]:
        told["optimization"] = tell_run(s, run)
    for batch in ("sensitivity", "workflow"):
        if state[batch]:
            runs = [each["name"] for each in state[batch]["runs"]]
            told[batch] = {**state[batch], "runs": runs}
    model = state["chat_model"]
    if model["agent"] == "claude_code" and not model["local"]:
        del told["chat_model"]
    told["log"] = [
        f"{each['time'][11:19]} {each['actor']}: {each['summary']}"
        + ("" if each["outcome"] == "done" else f" ({each['outcome']})")
        for each in state["log"]
    ]
    return told


@action(wait=wait_for_run, shows_network=True, tell=tell_state)
def get_state(
    s: Session,
    log_entries: Annotated[int, Field(ge=0, description="How many recent ones")] = 10,
    wait: Annotated[
        int,
        Field(
            ge=0,
            description="Seconds to wait for an optimization or a preset to be ready, "
            "at most 50 in one call",
        ),
    ] = 0,
) -> SessionState:
    """Start here. Get an overview of the shared session.

    Returns the shown network, on which all tools work, with its carriers and the
    columns of its buses, to use in `where`. If several are open, `networks` lists them
    for show_cases, and `cases` what is compared. Also whether the human previews your
    changes, your proposal, the selection, the last optimization, requests that wait for
    confirmation, and the recent log (UTC). `view` is what the human sees. To change a
    part of it, repeat the rest in show_statistics, show_overview and so on.
    """
    return s.summary(log_entries)


def name_select(
    s: Session,
    components: list[Ref] | None = None,
    groups: list[GroupRef] | None = None,
    mode: Mode = "replace",
    **_: object,
) -> str:
    parts = [f"all of the {one.group} '{one.label}'" for one in (groups or [])[:5]]
    if groups and len(groups) > 5:
        parts.append(f"{len(groups) - 5} more groups")
    if components:
        parts.append(label(components))
    if not parts:
        return "Clear the selection" if mode == "replace" else "Keep the selection"
    what = " and ".join(parts)
    return {
        "replace": f"Select {what}",
        "add": f"Also select {what}",
        "remove": f"Take {what} out of the selection",
        "toggle": f"Select {what}, or take it out",
    }[mode]


class SelectResult(TypedDict):
    selection: list[Selected]
    note: NotRequired[str]


@action(summary=name_select)
def select(
    s: Session,
    components: list[Ref] | None = None,
    groups: Annotated[
        list[GroupRef] | None,
        Field(description="Groups and composites, with all that belongs to them"),
    ] = None,
    mode: Annotated[
        Mode,
        Field(
            description="add and remove change what is selected. toggle removes the "
            "items if all of them are selected, and else adds them, as Ctrl+click does"
        ),
    ] = "replace",
    keep_charts: Annotated[
        bool,
        Field(
            description="Leave the charts of the statistics as they are, as a click on "
            "one of their marks does. By default they show only the selection"
        ),
    ] = False,
) -> SelectResult:
    """Set the shared selection, which the human sees in every view.

    It can mix groups, composites and components, and then means everything in any of
    them. Without items, it is cleared. A group stays one item that can be taken out
    again. Without one of its members, the others stay as single components.
    Components that you only propose cannot be selected.
    """
    for c in components or []:
        grid.require(s.network, c.type, c.name)
    names: dict[str, list[str]] = {}
    for one in groups or []:
        names.setdefault(one.group, []).append(one.label)
    for group, labels in names.items():
        require_label(s.network, group, *labels)
    s.choose(
        [(c.type, c.name) for c in components or []],
        [(one.group, one.label) for one in groups or []],
        mode,
        keep_charts,
    )
    result: SelectResult = {"selection": s.selection}
    if groups and not s.selection:
        result["note"] = "Nothing belongs to it."
    return result


def confirm_undo(s: Session) -> str | None:
    if s.actor == "human" or not s.preview or not s.undo_steps:
        return None
    return f"Take back the last change: {s.undo_steps[-1].summary}."


def undo_proposed(s: Session) -> Json:
    """Take back the last step of a proposal."""
    draft = s.proposal
    assert draft is not None
    if draft.steps[-1].action == LEAVE_OUT:
        raise ActionError("The last step left something out. Change it again.")
    s.forget_apply()
    step = draft.steps.pop()
    if not draft.steps:
        s.proposal = None
        return {"undone": step.summary}
    with s.on_draft(draft):
        s.network = step.before
        s.mark_changed(step.same_as)
    draft.follow(s.network)
    return {"undone": step.summary}


@action(
    confirm=confirm_undo,
    on_draft=undo_proposed,
    summary=lambda s: (
        f"Undo: {s.undo_steps[-1].summary}" if s.undo_steps else "Undo nothing"
    ),
)
def undo(s: Session) -> Json:
    """Take back the last change of the network, whoever made it.

    While your changes wait as a proposal, this takes back your last one. If the human
    previews your changes, they must confirm any other undo in the GUI.
    """
    if not s.undo_steps:
        raise ActionError("There is nothing to undo.")
    step = s.undo_steps.pop()
    s.redo_steps.append(go_to(s, step))
    return {"undone": step.summary}


def confirm_redo(s: Session) -> str | None:
    if s.actor == "human" or not s.redo_steps:
        return None
    step = s.redo_steps[-1]
    if not (step.needs_confirmation or s.preview):
        return None
    return f"Repeat what was undone: {step.summary}."


@action(
    confirm=confirm_redo,
    summary=lambda s: (
        f"Redo: {s.redo_steps[-1].summary}" if s.redo_steps else "Redo nothing"
    ),
    works_on_draft=False,
)
def redo(s: Session) -> Json:
    """Repeat the change that was undone last. Not possible after a new change."""
    if not s.redo_steps:
        raise ActionError("There is nothing to redo.")
    step = s.redo_steps.pop()
    s.undo_steps.append(go_to(s, step))
    return {"redone": step.summary}


def go_to(s: Session, step: UndoStep) -> UndoStep:
    """Restore the network of a step, and return the step that leads back."""
    back = UndoStep(
        step.summary,
        s.state_id,
        s.network,
        step.needs_confirmation,
        reverse(step.renames),
    )
    s.network, s.state_id = step.network, step.state_id
    s.follow_renames(step.renames)
    s.prune_selection()
    return back
