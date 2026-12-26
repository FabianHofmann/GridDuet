"""Define an action once; run it the same way for every caller.

There is no way to keep an action from the agent, because it must be able to do whatever
the human can do in the GUI. What the human has to decide gets a `confirm`.
"""

import inspect
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Literal, TypedDict, get_type_hints

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError, create_model

from pypsa_gui.core.grid import ActionError, Json
from pypsa_gui.core.parts import copy_network
from pypsa_gui.core.proposal import Proposal, ProposedStep
from pypsa_gui.core.runs import Actor
from pypsa_gui.core.selection import reverse
from pypsa_gui.core.session import Pending, Session, UndoStep, now

Confirm = Callable[..., str | None]


class Waiting(TypedDict):
    """The answer to an action that the human must confirm first."""

    status: Literal["waiting_for_confirmation"]
    confirmation_id: str
    reason: str
    hint: str


@dataclass(frozen=True)
class Action:
    name: str
    description: str
    parameters: type[BaseModel]
    result: TypeAdapter[Any]
    run: Callable[..., Any]
    summary: Callable[..., str] | None
    edits_network: bool
    confirm: Confirm | None
    works_on_draft: bool
    wait: Callable[..., None] | None
    on_draft: Callable[..., Any] | None

    @property
    def read_only(self) -> bool:
        return self.summary is None


ACTIONS: dict[str, Action] = {}


def action(
    summary: Callable[..., str] | None = None,
    edits_network: bool = False,
    confirm: Confirm | None = None,
    works_on_draft: bool = True,
    wait: Callable[..., None] | None = None,
    on_draft: Callable[..., Any] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register a function as an action.

    Its docstring and type annotations become the HTTP and MCP interface, and the
    types of the frontend.
    Without a `summary` for the log, the action only reads.
    Without `works_on_draft`, the agent cannot use it while its changes are a proposal.
    With `confirm`, it waits for the human whenever that returns a reason.
    `on_draft` runs instead while changes of the agent wait, and only on those.
    `wait` runs first, and does not keep others from using the session meanwhile.
    """

    def register(fn: Callable[..., Any]) -> Callable[..., Any]:
        hints = get_type_hints(fn, include_extras=True)
        fields: Json = {}
        for name, parameter in list(inspect.signature(fn).parameters.items())[1:]:
            empty = parameter.default is inspect.Parameter.empty
            fields[name] = (hints[name], ... if empty else parameter.default)
        parameters = create_model(
            f"{fn.__name__.title().replace('_', '')}Args",
            __config__=ConfigDict(extra="forbid"),
            **fields,
        )
        ACTIONS[fn.__name__] = Action(
            name=fn.__name__,
            description=inspect.cleandoc(fn.__doc__ or ""),
            parameters=parameters,
            result=TypeAdapter(hints["return"]),
            run=fn,
            summary=summary,
            edits_network=edits_network,
            confirm=confirm,
            works_on_draft=works_on_draft,
            wait=wait,
            on_draft=on_draft,
        )
        return fn

    return register


def validate(act: Action, arguments: Json) -> Json:
    try:
        model = act.parameters.model_validate(arguments)
    except ValidationError as error:
        problems = [
            f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}"
            for e in error.errors()
        ]
        raise ActionError("; ".join(problems)) from error
    return {name: getattr(model, name) for name in act.parameters.model_fields}


def call(session: Session, name: str, arguments: Json, actor: Actor) -> Any:
    act = ACTIONS.get(name)
    if act is None:
        raise ActionError(f"Unknown action '{name}'.")
    kwargs = validate(act, arguments)
    if act.wait:
        act.wait(session, **kwargs)
    if act.read_only:
        with session.lock:
            if actor == "agent" and session.proposal:
                with session.on_draft(session.proposal):
                    return act.result.dump_python(act.run(session, **kwargs))
            return act.result.dump_python(act.run(session, **kwargs))
    try:
        with session.lock:
            session.actor = actor
            if actor == "agent" and (session.preview or session.proposal):
                if act.edits_network:
                    return propose(session, act, kwargs)
                if session.proposal and act.on_draft:
                    result = act.result.dump_python(act.on_draft(session, **kwargs))
                    session.record(
                        act.name,
                        "proposed",
                        f"{act.name.capitalize()} the last proposed step",
                    )
                    return result
                if session.proposal and not act.works_on_draft:
                    raise ActionError(
                        "Not while your changes wait for the human. Call "
                        "propose_changes, say in `then` that you want to do this "
                        "next, and end your turn."
                    )
            reason = act.confirm(session, **kwargs) if act.confirm else None
            if reason:
                return ask(session, act, arguments, reason)
            return execute(session, act, kwargs)
    finally:
        session.publish()


def ask(session: Session, act: Action, arguments: Json, reason: str) -> Waiting:
    request = (session.actor, act.name, arguments)
    for old in session.pending.values():
        if (old.actor, old.action, old.arguments) == request:
            old.reason = reason
            pending = old
            break
    else:
        pending = Pending(
            uuid.uuid4().hex[:8], now(), session.actor, act.name, arguments, reason
        )
        session.pending[pending.id] = pending
        session.record(act.name, "waiting", reason)
    return {
        "status": "waiting_for_confirmation",
        "confirmation_id": pending.id,
        "reason": reason,
        "hint": "Nothing has changed yet. The human must confirm this in the GUI. "
        "Call get_state later to see the outcome in the log.",
    }


def execute(session: Session, act: Action, kwargs: Json) -> Any:
    before = copy_network(session.network) if act.edits_network else None
    result, summary = attempt(session, act, kwargs, before)
    if before is not None:
        session.undo_steps.append(
            UndoStep(
                summary,
                session.state_id,
                before,
                act.confirm is not None,
                reverse(session.renames),
            )
        )
        session.redo_steps.clear()
        session.mark_changed()
        session.prune_selection()
    session.record(act.name, "done", summary)
    follow_network(session)
    return result


def attempt(
    session: Session, act: Action, kwargs: Json, before: Any
) -> tuple[Any, str]:
    """Run an action. If it fails, restore the network and log it."""
    selection = session.copy_selection()
    session.renames = []
    summary = act.name
    try:
        summary = act.summary(session, **kwargs) if act.summary else ""
        return act.result.dump_python(act.run(session, **kwargs)), summary
    except Exception as error:
        if before is not None:
            session.network = before
            session.chosen, session.charted = selection
        session.record(act.name, "failed", f"{summary}: {error}")
        if isinstance(error, ActionError):
            raise
        raise ActionError(f"{type(error).__name__}: {error}") from error


def propose(session: Session, act: Action, kwargs: Json) -> Any:
    """Make a change of the agent on a copy, for the human to look at."""
    is_new = session.proposal is None
    proposal = session.proposal or session.start_proposal()
    selection = session.copy_selection()
    try:
        with session.on_draft(proposal):
            before = copy_network(session.network)
            result, summary = attempt(session, act, kwargs, before)
            session.mark_changed()
    except ActionError:
        if is_new:
            session.proposal = None
        raise
    finally:
        session.chosen, session.charted = selection
    proposal.steps.append(
        ProposedStep(act.name, kwargs, summary, before, renames=session.renames)
    )
    proposal.follow(session.network)
    session.forget_apply()
    session.record(act.name, "proposed", summary)
    return result


def follow_network(session: Session) -> None:
    """Repeat the steps of a proposal after the network below it has changed."""
    old = session.proposal
    if old is None or old.base_id == session.state_id:
        return
    new = Proposal(
        old.id,
        session.state_id,
        copy_network(session.network),
        old.state_id,
        old.title,
        old.then,
    )
    selection = session.copy_selection()
    with session.on_draft(new):
        for step in old.steps:
            before = copy_network(session.network)
            problem = None
            session.renames = []
            try:
                ACTIONS[step.action].run(session, **step.arguments)
            except Exception as error:
                session.network = before
                problem = str(error) or type(error).__name__
                session.renames = []
            # It stays in the list, because it may fit again after the next change.
            new.steps.append(
                replace(step, before=before, problem=problem, renames=session.renames)
            )
        session.mark_changed()
    session.chosen, session.charted = selection
    new.follow(session.network)
    session.proposal = new
    session.forget_apply()


def resolve(session: Session, confirmation_id: str, approve: bool) -> Any:
    """Grant or deny a confirmation. Only the GUI may call this."""
    try:
        with session.lock:
            pending = session.pending.get(confirmation_id)
            if pending is None:
                raise ActionError("This confirmation does not exist any more.")
            act = ACTIONS[pending.action]
            session.actor = pending.actor
            if not approve:
                del session.pending[confirmation_id]
                session.record(act.name, "denied", pending.reason)
                return {"status": "denied"}
            kwargs = validate(act, pending.arguments)
            assert act.confirm is not None
            try:
                reason = act.confirm(session, **kwargs)
            except ActionError as error:
                del session.pending[confirmation_id]
                session.record(act.name, "failed", str(error))
                raise
            if reason and reason != pending.reason:
                pending.reason = reason
                raise ActionError("The network changed. Read the request again.")
            del session.pending[confirmation_id]
            return execute(session, act, kwargs)
    finally:
        session.publish()
