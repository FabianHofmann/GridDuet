"""Look at the shared session, select in it and undo changes."""

from typing import Annotated

from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.grid import ActionError, Json
from pypsa_gui.core.refs import Ref, label
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session, SessionState, UndoStep


@action()
def get_state(
    s: Session,
    log_entries: Annotated[int, Field(ge=0, description="How many recent ones")] = 20,
) -> SessionState:
    """Start here. Get an overview of the shared session.

    Returns the open network, component counts, the selection, the status of the
    optimization, requests that wait for confirmation, and the recent log.
    """
    return s.summary(log_entries)


@action(
    summary=lambda s, components: (
        f"Select {label(components)}" if components else "Clear the selection"
    )
)
def select(s: Session, components: list[Ref]) -> Json:
    """Set the shared selection, which the human sees in every view.

    An empty list clears it.
    """
    for c in components:
        grid.require(s.network, c.type, c.name)
    s.selection = [{"type": c.type, "name": c.name} for c in components]
    return {"selection": s.selection}


@action(
    summary=lambda s: (
        f"Undo: {s.undo_steps[-1].summary}" if s.undo_steps else "Undo nothing"
    )
)
def undo(s: Session) -> Json:
    """Take back the last change of the network, whoever made it."""
    if not s.undo_steps:
        raise ActionError("There is nothing to undo.")
    step = s.undo_steps.pop()
    s.redo_steps.append(go_to(s, step))
    return {"undone": step.summary}


def confirm_redo(s: Session) -> str | None:
    step = s.redo_steps[-1] if s.redo_steps else None
    if s.actor == "human" or step is None or not step.needs_confirmation:
        return None
    return f"Repeat what was undone: {step.summary}."


@action(
    confirm=confirm_redo,
    summary=lambda s: (
        f"Redo: {s.redo_steps[-1].summary}" if s.redo_steps else "Redo nothing"
    ),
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
