"""Look at the changes that the agent proposes, and decide on them."""

from typing import Annotated, Any, TypedDict

from pydantic import Field

from gridduet.core import checks, grid, overrides
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.document import UndoStep
from gridduet.core.grid import ActionError, Item, Json
from gridduet.core.overrides import ProposedOverride, ProposedValue
from gridduet.core.parts import copy_network
from gridduet.core.proposal import (
    LEAVE_OUT,
    Change,
    Proposal,
    ProposalInfo,
    ProposedStep,
    leave_out,
)
from gridduet.core.refs import Ref, label
from gridduet.core.registry import action
from gridduet.core.selection import reverse
from gridduet.core.session import Session

MOST_NAMES = 10
"""In a confirmation. The bar with the proposal shows all of them."""


class Preview(TypedDict):
    version: int
    total: int
    changes: list[Change]
    items: list[Item]
    """The added and changed components, as they would be."""
    overrides: list[ProposedOverride]
    override_values: list[ProposedValue]
    findings: list[str]
    """What stands out with the changes, but not without them. See check_network."""


class Proposed(ProposalInfo):
    findings: list[str]
    """What is hardly meant like this. Correct it, or say why it is right."""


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
    if not s.decision.applied and s.decision.actor == "agent":
        return "You have discarded your last changes."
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
) -> Proposed:
    """Hand your changes over to the human, once they are complete.

    With `preview` in get_state, your changes only happen on a copy. You see them in
    all tools, but the human must apply them. Then end your turn. Do not optimize or
    save before that: put it in `then`, and you are asked to go on with it.
    """
    if s.proposal is None:
        raise ActionError(f"Nothing to propose. {why_nothing(s)}")
    s.proposal.title, s.proposal.then = title, then
    findings = checks.new_since(s.network, s.proposal.network)
    return {**s.proposal.info(), "findings": findings}


def tell_changes(s: Session, answer: Any) -> Any:
    """Of what changes, the values before and after say enough."""
    if answer is None:
        return None
    new = {(c["type"], c["name"]) for c in answer["changes"] if c["kind"] == "added"}
    shown = {"attribute", "before", "after"}
    changes = [
        {
            **change,
            "values": [
                {k: v for k, v in value.items() if k in shown or v}
                for value in change["values"]
            ],
        }
        for change in answer["changes"]
    ]
    items = [each for each in answer["items"] if (each["type"], each["name"]) in new]
    return {**answer, "changes": changes, "items": items}


@action(tell=tell_changes)
def get_proposal(
    s: Session, limit: Annotated[int, Field(ge=1)] = 100
) -> Preview | None:
    """List what the agent proposes to change, value by value."""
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
        "overrides": overrides.compare(s.network, s.proposal.network),
        "override_values": overrides.compare_values(s.network, s.proposal.network),
        "findings": checks.new_since(s.network, s.proposal.network),
    }


def check_proposal(s: Session, version: int) -> None:
    if require(s).state_id != version:
        raise ActionError("The proposal has changed. Look at it again.")
    if not require(s).changes and not require(s).parts:
        raise ActionError("The proposal changes nothing.")


def confirm_apply(s: Session, version: int) -> str | None:
    if s.actor == "human":
        return None
    check_proposal(s, version)
    proposal = require(s)
    text = f"Apply the changes that the agent calls “{proposal.headline}”:"
    for kind in ("added", "changed", "removed"):
        found = [
            f"{c['type']} '{c['name']}'" for c in proposal.changes if c["kind"] == kind
        ]
        if found:
            more = f" and {len(found) - MOST_NAMES} more"
            names = ", ".join(found[:MOST_NAMES]) + more * (len(found) > MOST_NAMES)
            text += f" {len(found)} {kind}: {names}."
    if proposal.parts:
        text += f" New: {', '.join(proposal.parts)}."
    if proposal.dropped:
        text += f" Left out, because it does not fit: {'; '.join(proposal.dropped)}."
    return text


@action(
    summary=lambda s, version: f"Apply: {require(s).headline}", confirm=confirm_apply
)
def apply_proposal(
    s: Session,
    version: Annotated[int, Field(description="From `proposal` in get_state")],
) -> Json:
    """Make the proposed changes. They become one step for undo.

    The human must confirm it. Call it only if they ask you to apply. Usually
    propose_changes is enough, because they can apply the changes themselves.
    """
    check_proposal(s, version)
    proposal = s.decide(True)
    needs_confirmation = any(c["kind"] == "removed" for c in proposal.changes)
    renames = proposal.renames
    s.undo_steps.append(
        UndoStep(
            proposal.headline,
            s.state_id,
            s.network,
            needs_confirmation,
            reverse(renames),
        )
    )
    s.redo_steps.clear()
    s.network, s.state_id = proposal.network, proposal.state_id
    s.follow_renames(renames)
    s.prune_selection()
    return {"applied": len(proposal.changes)}


def name_discarded(s: Session, components: list[Ref] | None = None) -> str:
    if components:
        return f"Leave out {label(components)}"
    return f"Discard: {require(s).headline}"


@action(summary=name_discarded)
def discard_proposal(
    s: Session,
    components: Annotated[
        list[Ref] | None,
        Field(
            min_length=1,
            description="Only what is proposed for these, and for what cannot be "
            "without them. The rest stays proposed",
        ),
    ] = None,
) -> Json:
    """Throw the proposed changes away, all or some. To take back the last, use undo."""
    if components is None:
        return {"discarded": len(s.decide(False).changes)}
    proposal = require(s)
    count = len(proposal.changes)
    base = s.network
    with s.on_draft(proposal):
        before = copy_network(s.network)
        try:
            found = leave_out(base, s.network, components, proposal.steps)
        except Exception:
            s.network = before
            raise
        s.mark_changed()
    step = ProposedStep(
        LEAVE_OUT,
        {"components": found},
        name_discarded(s, components),
        before,
        actor=s.actor,
    )
    proposal.steps.append(step)
    proposal.follow(s.network)
    s.forget_apply()
    if not proposal.changes and not proposal.parts:
        s.decide(False)
        return {"discarded": count}
    return {"discarded": count - len(proposal.changes)}


def confirm_preview(s: Session, on: bool) -> str | None:
    if s.actor == "human" or on or not s.preview:
        return None
    return "Let the agent change the network directly, without a preview."


@action(
    summary=lambda s, on: (
        "Look at changes of the agent first" if on else "Let the agent change directly"
    ),
    confirm=confirm_preview,
)
def set_preview(s: Session, on: bool) -> Json:
    """Choose whether changes of the agent wait until the human applies them.

    The human must confirm it if you turn this off.
    """
    s.preview = on
    return {"preview": on}
