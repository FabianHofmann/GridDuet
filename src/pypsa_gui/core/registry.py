"""Define an action once; run it the same way for every caller."""

import inspect
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, TypedDict, get_type_hints

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError, create_model

from pypsa_gui.core.grid import ActionError, Json
from pypsa_gui.core.runs import Actor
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

    @property
    def read_only(self) -> bool:
        return self.summary is None


ACTIONS: dict[str, Action] = {}


def action(
    summary: Callable[..., str] | None = None,
    edits_network: bool = False,
    confirm: Confirm | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register a function as an action.

    Its docstring and type annotations become the HTTP and MCP interface, and the
    types of the frontend.
    Without a `summary` for the log, the action only reads.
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
    if act.read_only:
        with session.lock:
            return act.result.dump_python(act.run(session, **kwargs))
    try:
        with session.lock:
            session.actor = actor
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
    before = session.network.copy() if act.edits_network else None
    selection = [ref.copy() for ref in session.selection]
    summary = act.name
    try:
        summary = act.summary(session, **kwargs) if act.summary else ""
        result = act.result.dump_python(act.run(session, **kwargs))
    except Exception as error:
        if before is not None:
            session.network, session.selection = before, selection
        session.record(act.name, "failed", f"{summary}: {error}")
        if isinstance(error, ActionError):
            raise
        raise ActionError(f"{type(error).__name__}: {error}") from error
    if before is not None:
        session.undo_steps.append(
            UndoStep(summary, session.state_id, before, act.confirm is not None)
        )
        session.redo_steps.clear()
        session.mark_changed()
        session.prune_selection()
    session.record(act.name, "done", summary)
    return result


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
