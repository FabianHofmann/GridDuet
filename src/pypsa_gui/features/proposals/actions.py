"""Look at the changes that the agent proposes, and decide on them."""

from typing import Annotated, TypedDict

from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import CATALOGUE
from pypsa_gui.core.grid import ActionError, Item, Json
from pypsa_gui.core.proposal import Change, Proposal, ProposalInfo, same_parts
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session, UndoStep


class Preview(TypedDict):
    version: int
    total: int
    changes: list[Change]
    items: list[Item]
    """The added and changed components, as they would be."""


def require(s: Session) -> Proposal:
    if s.proposal is None:
        raise ActionError("There are no proposed changes.")
    return s.proposal


def why_nothing(s: Session) -> str:
    if not s.preview:
        return "Your changes are applied already, because the preview is off."
    if s.decision is None:
        return "You have changed nothing yet."
    done = "applied" if s.decision.applied else "discarded"
    return f"The human has {done} your last changes already. Go on from there."


@action(summary=lambda s, title, **_: f"Propose: {title}")
def propose_changes(
    s: Session,
    title: Annotated[
        str, Field(min_length=1, max_length=120, description="A few plain words")
    ],
    then: Annotated[
        str | None,
        Field(max_length=300, description="What you do next, if anything is left"),
    ] = None,
) -> ProposalInfo:
    """Hand your changes over to the human, once they are complete.

    With `preview` in get_state, your changes only happen on a copy. You see them in
    all tools, but the human must apply them. Then end your turn. Do not optimize or
    save before that: put it in `then`, and you are asked to go on with it.
    """
    if s.proposal is None:
        raise ActionError(f"Nothing to propose. {why_nothing(s)}")
    s.proposal.title, s.proposal.then = title, then
    return s.proposal.info()


@action(human_only=True)
def get_proposal(
    s: Session, limit: Annotated[int, Field(ge=1)] = 100
) -> Preview | None:
    """What the agent wants to change."""
    if s.proposal is None:
        return None
    changes = s.proposal.changes
    with s.on_draft(s.proposal):
        draft = s.inputs
    items = []
    for type_ in CATALOGUE:
        names = [
            change["name"]
            for change in changes[:limit]
            if change["type"] == type_ and change["kind"] != "removed"
        ]
        if names:
            items += grid.read(draft, type_, names)
    return {
        "version": s.proposal.state_id,
        "total": len(changes),
        "changes": changes[:limit],
        "items": items,
    }


@action(summary=lambda s, version: f"Apply: {require(s).headline}", human_only=True)
def apply_proposal(s: Session, version: int) -> Json:
    """Make the proposed changes. They become one step for undo."""
    if require(s).state_id != version:
        raise ActionError("The proposal has changed. Look at it again.")
    if not require(s).changes and same_parts(s.network, require(s).network):
        raise ActionError("The proposal changes nothing.")
    proposal = s.decide(True)
    needs_confirmation = any(c["kind"] == "removed" for c in proposal.changes)
    s.undo_steps.append(
        UndoStep(proposal.headline, s.state_id, s.network, needs_confirmation)
    )
    s.redo_steps.clear()
    s.network, s.state_id = proposal.network, proposal.state_id
    s.prune_selection()
    return {"applied": len(proposal.changes)}


@action(summary=lambda s: f"Discard: {require(s).headline}", human_only=True)
def discard_proposal(s: Session) -> Json:
    """Throw the proposed changes away."""
    return {"discarded": len(s.decide(False).changes)}


@action(
    summary=lambda s, on: (
        "Look at changes of the agent first" if on else "Let the agent change directly"
    ),
    human_only=True,
)
def set_preview(s: Session, on: bool) -> Json:
    """Choose whether changes of the agent wait until the human applies them."""
    s.preview = on
    return {"preview": on}
