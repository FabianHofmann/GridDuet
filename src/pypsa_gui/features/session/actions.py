"""Look at the shared session, select in it and undo changes."""

import time
from typing import Annotated, Any

from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.grid import ActionError, Json
from pypsa_gui.core.refs import Ref, label
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Selected, Session, SessionState, UndoStep


def wait_for_run(s: Session, wait: int, **_: Any) -> None:
    end = time.monotonic() + wait
    while s.run and s.run.status == "running" and time.monotonic() < end:
        time.sleep(0.1)


@action(wait=wait_for_run)
def get_state(
    s: Session,
    log_entries: Annotated[int, Field(ge=0, description="How many recent ones")] = 20,
    wait: Annotated[
        int,
        Field(ge=0, le=50, description="Seconds to wait for an optimization to end"),
    ] = 0,
) -> SessionState:
    """Start here. Get an overview of the shared session.

    Returns the open network, whether the human previews your changes, your
    proposal, component counts, the selection, the status of the optimization, requests
    that wait for confirmation, and the recent log. `view` is what the human sees. To
    change a part of it, repeat the rest in show_statistics, show_overview and so on.
    """
    return s.summary(log_entries)


@action(
    summary=lambda s, components, keep_charts=False: (
        f"Select {label(components)}" if components else "Clear the selection"
    )
)
def select(
    s: Session,
    components: list[Ref],
    keep_charts: Annotated[
        bool,
        Field(
            description="Leave the charts of the statistics as they are, as a click on "
            "one of their marks does. By default they show only the selection"
        ),
    ] = False,
) -> Json:
    """Set the shared selection, which the human sees in every view.

    An empty list clears it. Components that you only propose cannot be selected.
    """
    for c in components:
        grid.require(s.network, c.type, c.name)
    selection: list[Selected] = [{"type": c.type, "name": c.name} for c in components]
    s.choose(selection, keep_charts=keep_charts)
    return {"selection": s.selection}


def confirm_undo(s: Session) -> str | None:
    if s.actor == "human" or not s.preview or not s.undo_steps:
        return None
    return f"Take back the last change: {s.undo_steps[-1].summary}."


def undo_proposed(s: Session) -> Json:
    """Take back the last step of a proposal."""
    draft = s.proposal
    assert draft is not None
    s.forget_apply()
    step = draft.steps.pop()
    if not draft.steps:
        s.proposal = None
        return {"undone": step.summary}
    with s.on_draft(draft):
        s.network = step.before
        s.mark_changed()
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

    While your changes wait as a proposal, this takes back your last one.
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
    back = UndoStep(step.summary, s.state_id, s.network, step.needs_confirmation)
    s.network, s.state_id = step.network, step.state_id
    s.prune_selection()
    return back
