"""Look at the shared session, select in it and undo changes."""

import time
from typing import Annotated, Any

from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.grid import ActionError, Json
from pypsa_gui.core.proposal import Proposal, compare
from pypsa_gui.core.refs import Ref, label
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session, SessionState, UndoStep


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
    that wait for confirmation, and the recent log.
    """
    return s.summary(log_entries)


@action(
    summary=lambda s, components: (
        f"Select {label(components)}" if components else "Clear the selection"
    )
)
def select(s: Session, components: list[Ref]) -> Json:
    """Set the shared selection, which the human sees in every view.

    An empty list clears it. Components that you only propose cannot be selected.
    """
    for c in components:
        grid.require(s.network, c.type, c.name)
    s.selection = [{"type": c.type, "name": c.name} for c in components]
    return {"selection": s.selection}


def draft_of_agent(s: Session) -> Proposal | None:
    return s.proposal if s.actor == "agent" else None


def next_undo(s: Session) -> str:
    draft = draft_of_agent(s)
    steps = draft.steps if draft else s.undo_steps
    return f"Undo: {steps[-1].summary}" if steps else "Undo nothing"


def confirm_undo(s: Session) -> str | None:
    is_direct = s.actor == "human" or not s.preview
    if is_direct or s.proposal is not None or not s.undo_steps:
        return None
    return f"Take back the last change: {s.undo_steps[-1].summary}."


@action(confirm=confirm_undo, summary=next_undo)
def undo(s: Session) -> Json:
    """Take back the last change of the network, whoever made it.

    While your changes wait as a proposal, this takes back your last one.
    """
    draft = draft_of_agent(s)
    if draft is not None:
        return undo_proposed(s, draft)
    if not s.undo_steps:
        raise ActionError("There is nothing to undo.")
    step = s.undo_steps.pop()
    s.redo_steps.append(go_to(s, step))
    return {"undone": step.summary}


def undo_proposed(s: Session, draft: Proposal) -> Json:
    if not draft.steps:
        raise ActionError("There is nothing to undo.")
    step = draft.steps.pop()
    if not draft.steps:
        s.proposal = None
        return {"undone": step.summary}
    with s.on_draft(draft):
        s.network = step.before
        s.mark_changed()
    draft.changes = compare(s.network, draft.network)
    return {"undone": step.summary}


def confirm_redo(s: Session) -> str | None:
    if s.actor == "human" or s.proposal is not None or not s.redo_steps:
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
