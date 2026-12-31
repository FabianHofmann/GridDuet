"""Define an action once; run it the same way for every caller.

There is no way to keep an action from the agent, because it must be able to do whatever
the human can do in the GUI. What the human has to decide gets a `confirm`.
"""

import inspect
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Literal, TypedDict, cast, get_type_hints

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError, create_model

from gridduet.core.document import UndoStep
from gridduet.core.grid import ActionError, Json
from gridduet.core.parts import copy_network
from gridduet.core.proposal import (
    LEAVE_OUT,
    Proposal,
    ProposedStep,
    compare,
    leave_out,
)
from gridduet.core.runs import Actor
from gridduet.core.selection import reverse
from gridduet.core.session import Pending, Session, now

Confirm = Callable[..., str | None]
Content = Literal["inputs", "compared inputs", "results", "compared results"]
"""What a view has its numbers from: one case, or all that are compared."""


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
    any_network: bool
    shows_network: bool
    about: Callable[..., int] | None
    uses_web: bool
    keeps_results: Callable[..., bool] | None
    settle: Callable[..., Json] | None
    shows: Callable[..., Content | None] | None
    tell: Callable[[Session, Any], Any] | None

    @property
    def read_only(self) -> bool:
        return self.summary is None


ACTIONS: dict[str, Action] = {}


@dataclass(frozen=True)
class Later:
    """The answer of an action that takes long. `run` finds it without the lock."""

    run: Callable[[], Any]
    now: Any
    """What to answer where nobody waits, such as for a confirmation."""
    waits: bool
    is_done: bool


def later[T](
    run: Callable[[], T],
    now: T | None = None,
    waits: bool = True,
    is_done: bool = False,
) -> T:
    """Return this from an action to do the rest of it while others use the session.

    `run` must not read what they can change, such as the network itself. For the
    caller, it is as if the action had returned what `run` does, or `now` without
    `waits`. An action with a summary has to put its end into the log by itself,
    unless it `is_done` and only its answer waits for something.
    """
    return cast(T, Later(run, now, waits, is_done))


def dump(act: Action, answer: Any) -> Any:
    return answer if isinstance(answer, Later) else act.result.dump_python(answer)


def finish(act: Action, answer: Any) -> Any:
    """Needs to be without the lock."""
    if isinstance(answer, Later):
        return act.result.dump_python(answer.run() if answer.waits else answer.now)
    return answer


def action(
    summary: Callable[..., str] | None = None,
    edits_network: bool = False,
    confirm: Confirm | None = None,
    works_on_draft: bool = True,
    wait: Callable[..., None] | None = None,
    on_draft: Callable[..., Any] | None = None,
    any_network: bool = False,
    shows_network: bool = False,
    about: Callable[..., int] | None = None,
    uses_web: bool = False,
    keeps_results: Callable[..., bool] | None = None,
    settle: Callable[..., Json] | None = None,
    shows: Callable[..., Content | None] | None = None,
    tell: Callable[[Session, Any], Any] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register a function as an action.

    Its docstring and type annotations become the HTTP and MCP interface, and the
    types of the frontend.
    Without a `summary` for the log, the action only reads.
    Without `works_on_draft`, the agent cannot use it while its changes are a proposal.
    With `confirm`, it waits for the human whenever that returns a reason.
    `on_draft` runs instead while changes of the agent wait, and only on those.
    With `any_network`, its arguments say which network it is about. With
    `shows_network`, its result says which one is shown from then on. The agent cannot
    use any other action on a network that it does not know of.
    `settle` puts what a rule stands for into the arguments before the human sees it.
    `about` finds the network that a confirmation is about, if not the shown one.
    `uses_web` tells agents that it reaches beyond this computer.
    `keeps_results` says if an edit changes nothing that is optimized, so that the
    results stay up to date. It is asked before the edit.
    `shows` says what the view that it opens depends on, for links to it.
    `tell` leaves out of the answer what only the page needs, before an agent reads it.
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
            any_network=any_network or shows_network,
            shows_network=shows_network,
            about=about,
            uses_web=uses_web,
            keeps_results=keeps_results,
            settle=settle,
            shows=shows,
            tell=tell,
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
            check_network(session, act, actor)
            if actor == "agent" and session.proposal:
                with session.on_draft(session.proposal):
                    result = dump(act, act.run(session, **kwargs))
            else:
                result = dump(act, act.run(session, **kwargs))
            note_network(session, act, actor)
        return finish(act, result)
    try:
        with session.lock:
            session.actor = actor
            check_network(session, act, actor)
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
            if act.settle:
                kwargs = act.settle(session, **kwargs)
                arguments = act.parameters(**kwargs).model_dump(mode="json")
            reason = act.confirm(session, **kwargs) if act.confirm else None
            if reason:
                return ask(session, act, arguments, kwargs, reason)
            result = execute(session, act, kwargs)
            note_network(session, act, actor)
    finally:
        session.publish()
    return finish(act, result)


def check_network(session: Session, act: Action, actor: Actor) -> None:
    """The human can show another network while the agent works on one."""
    if actor != "agent":
        return
    shown, known = session.document.id, session.known_to_agent
    if known in {None, shown} or act.any_network:
        return
    names = session.names()
    before = f"'{names[known]}' ({known})" if known in names else "the one before"
    raise ActionError(
        f"Nothing was done: the human now shows the network '{names[shown]}' ({shown}) "
        f"instead of {before}. Call get_state to go on with it, or show_cases with "
        "`networks` to go back."
    )


def note_network(session: Session, act: Action, actor: Actor) -> None:
    """Remember which network the agent knows to be shown, once it was told."""
    if actor == "agent" and (act.shows_network or not act.any_network):
        session.known_to_agent = session.document.id


def ask(
    session: Session, act: Action, arguments: Json, kwargs: Json, reason: str
) -> Waiting:
    network = act.about(session, **kwargs) if act.about else session.document.id
    request = (session.actor, act.name, arguments, network)
    for old in session.pending.values():
        if (old.actor, old.action, old.arguments, old.network) == request:
            old.reason = reason
            pending = old
            break
    else:
        pending = Pending(
            uuid.uuid4().hex[:8],
            now(),
            session.actor,
            act.name,
            arguments,
            reason,
            network,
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
    same_as = state_kept(session, act, kwargs)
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
        session.mark_changed(same_as)
        session.prune_selection()
    if not isinstance(result, Later) or result.is_done:
        session.record(act.name, "done", summary)
    session.carry_shapes(session.document)
    follow_network(session)
    return result


def state_kept(session: Session, act: Action, kwargs: Json) -> int | None:
    """The state before an edit, if its results count after it as well."""
    if act.keeps_results and act.keeps_results(session, **kwargs):
        return session.state_id
    return None


def attempt(
    session: Session, act: Action, kwargs: Json, before: Any
) -> tuple[Any, str]:
    """Run an action. If it fails, restore the network and log it."""
    kept = session.before_renames()
    session.renames = []
    summary = act.name
    try:
        summary = act.summary(session, **kwargs) if act.summary else ""
        return dump(act, act.run(session, **kwargs)), summary
    except Exception as error:
        if before is not None:
            session.network = before
            session.go_back(kept)
        session.record(act.name, "failed", f"{summary}: {error}")
        if isinstance(error, ActionError):
            raise
        raise ActionError(f"{type(error).__name__}: {error}") from error


def propose(session: Session, act: Action, kwargs: Json) -> Any:
    """Make a change of the agent on a copy, for the human to look at."""
    is_new = session.proposal is None
    proposal = session.proposal or session.start_proposal()
    kept = session.before_renames()
    try:
        with session.on_draft(proposal):
            before, state_before = copy_network(session.network), session.state_id
            if act.settle:
                kwargs = act.settle(session, **kwargs)
            same_as = state_kept(session, act, kwargs)
            result, summary = attempt(session, act, kwargs, before)
            session.mark_changed(same_as)
    except ActionError:
        if is_new:
            session.proposal = None
        raise
    finally:
        session.go_back(kept)
    proposal.steps.append(
        ProposedStep(
            act.name,
            kwargs,
            summary,
            before,
            renames=session.renames,
            same_as=state_before,
        )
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
    kept = session.before_renames()
    same_as: int | None = session.state_id
    base = session.network
    with session.on_draft(new):
        for step in old.steps:
            before = copy_network(session.network)
            problem, summary, same_before = None, step.summary, same_as
            session.renames = []
            if step.action == LEAVE_OUT:
                step = replay_left_out(step, base, session.network, before, new.steps)
                new.steps.append(step)
                same_as = None
                if step.problem:
                    session.network = before
                continue
            act = ACTIONS[step.action]
            try:
                # It can name values that the human has changed.
                summary = act.summary(session, **step.arguments) if act.summary else ""
                is_kept = state_kept(session, act, step.arguments) is not None
                act.run(session, **step.arguments)
                same_as = same_as if is_kept else None
            except Exception as error:
                session.network = before
                problem = str(error) or type(error).__name__
                session.renames = []
            # It stays in the list, because it may fit again after the next change.
            new.steps.append(
                replace(
                    step,
                    before=before,
                    problem=problem,
                    summary=summary,
                    renames=session.renames,
                    same_as=same_before,
                )
            )
        session.mark_changed(same_as)
    session.go_back(kept)
    new.follow(session.network)
    session.proposal = new
    session.forget_apply()


def replay_left_out(
    step: ProposedStep, base: Any, draft: Any, before: Any, steps: list[ProposedStep]
) -> ProposedStep:
    """What the human left out stays out, as far as it is still proposed."""
    changed = {(c["type"], c["name"]) for c in compare(base, draft)}
    wanted = [
        ref for ref in step.arguments["components"] if (ref.type, ref.name) in changed
    ]
    problem = None
    try:
        leave_out(base, draft, wanted, steps)
    except Exception as error:
        problem = str(error) or type(error).__name__
    return replace(step, before=before, problem=problem, same_as=None)


def resolve(session: Session, confirmation_id: str, approve: bool) -> Any:
    """Grant or deny a confirmation. Only the GUI may call this."""
    asked = session.pending.get(confirmation_id)
    if approve and asked is not None and (wait := ACTIONS[asked.action].wait):
        wait(session, **asked.arguments)
    try:
        with session.lock:
            pending = session.pending.get(confirmation_id)
            if pending is None:
                raise ActionError("This confirmation does not exist any more.")
            session.actor = pending.actor
            if ACTIONS[pending.action].any_network:
                return decide(session, pending, approve)
            # The human may look at another network meanwhile.
            with session.at(pending.network):
                return decide(session, pending, approve)
    finally:
        session.publish()


def decide(session: Session, pending: Pending, approve: bool) -> Any:
    act = ACTIONS[pending.action]
    if not approve:
        del session.pending[pending.id]
        session.record(act.name, "denied", pending.reason)
        return {"status": "denied"}
    kwargs = validate(act, pending.arguments)
    assert act.confirm is not None
    try:
        reason = act.confirm(session, **kwargs)
    except ActionError as error:
        del session.pending[pending.id]
        session.record(act.name, "failed", str(error))
        raise
    if reason and reason != pending.reason:
        pending.reason = reason
        raise ActionError("The network changed. Read the request again.")
    del session.pending[pending.id]
    result = execute(session, act, kwargs)
    return result.now if isinstance(result, Later) else result
