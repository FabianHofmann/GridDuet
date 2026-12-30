"""What a report says about other networks and about runs, which may be gone later.

The file of a network has no other network, and the next sensitivity or workflow
replaces the runs. So a block about them keeps what it said when it was made, with a
mark of each source. The marks tell whether a source has changed since, and find it to
renew the block.
"""

import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from hashlib import blake2b
from typing import Any, Literal, Self, TypedDict
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

from gridduet.core.batch import PROCESS, Batch
from gridduet.core.document import Document
from gridduet.core.grid import ActionError
from gridduet.core.session import Session
from gridduet.core.sweep import Sweep
from gridduet.features.results.changes.changes import TopicChanges


class Mark(BaseModel):
    """One network that a block is about, as it was then."""

    name: str
    is_own: bool
    """It has the report. In a copy of the network, that is the copy."""
    of: Literal["inputs", "results", "runs"]
    id: int
    state: int
    """Of the inputs. This and the id hold only as long as the process."""
    inputs: str | None = None
    """The digest of the inputs, for another session or a copy of the network."""
    run: str | None = None
    """Of its own results, or None before the first run."""
    batch: str | None = None
    """Tells its runs from those of another sensitivity or workflow."""
    batch_key: str | None = None
    """What was varied. Another one with the same takes its place."""
    batch_name: str | None = None


class Kept(BaseModel):
    process: str
    marks: list[Mark] = Field(min_length=1)

    @model_validator(mode="after")
    def has_own(self) -> Self:
        if not any(mark.is_own for mark in self.marks):
            raise ValueError("the network of the report is missing")
        return self


class KeptComparison(Kept):
    """What explain_changes said about two cases."""

    marks: list[Mark] = Field(min_length=2, max_length=2)
    topics: list[TopicChanges]
    note: str

    @model_validator(mode="before")
    @classmethod
    def from_older(cls, found: Any) -> Any:
        """Files had only comparisons of two networks at first."""
        if not isinstance(found, dict) or "networks" not in found:
            return found
        try:
            keys = ("networks", "ids", "states", "runs")
            sides = list(zip(*(found[key] for key in keys), strict=True))
            own = found["own"]
        except (KeyError, TypeError) as error:
            raise ValueError("the comparison is damaged") from error
        marks = [
            {
                "name": name,
                "is_own": i == own,
                "of": "results",
                "id": id_,
                "state": state,
                "run": run,
            }
            for i, (name, id_, state, run) in enumerate(sides)
        ]
        return {k: found.get(k) for k in ("process", "topics", "note")} | {
            "marks": marks
        }


class Freshness(TypedDict):
    networks: list[str]
    """Their names, in the order of the block."""
    ids: list[int | None]
    """Null for one that is not open."""
    is_outdated: bool
    """Something that it is about has changed since. Renew it with `renew` of
    edit_report."""
    missing: str
    """What has to be done before it can be renewed, or empty."""


def new_id() -> str:
    return uuid4().hex[:6]


def run_of(document: Document) -> str | None:
    return None if document.solved is None else document.run_key


def state_of(document: Document, state_id: int | None = None) -> int:
    """Changes with the inputs, and undo brings the last one back."""
    state_id = document.state_id if state_id is None else state_id
    return document.same_inputs.get(state_id, state_id)


def key_of(batch: Batch) -> str:
    """What it varies, without the values. A title does not tell all of that."""
    if not isinstance(batch, Sweep):
        return batch.kind
    setup = batch.setup
    names = None if setup.names is None else sorted(setup.names)
    about = [setup.type, setup.attribute, setup.change, names, setup.scenario]
    return json.dumps(about)


def mark_of(batch: Batch) -> str:
    """Another one if they were run again, also in another session."""
    solved = [[run.name, run.solved_at] for run in batch.runs if run.solved is not None]
    about = json.dumps([batch.results_key, batch.key, solved])
    return blake2b(about.encode(), digest_size=12).hexdigest()


def is_busy(batch: Batch) -> bool:
    return any(run.step.status in {"waiting", "running"} for run in batch.runs)


def uses_batch(document: Document, runs: Sequence[str | None]) -> bool:
    """Whether some of these runs are not the results of the network itself."""
    return any(run in document.runs and run != document.own_run for run in runs)


def mark(
    s: Session, document: Document, of: Literal["inputs", "results", "runs"]
) -> Mark:
    found = Mark(
        name=s.names()[document.id],
        is_own=document is s.document,
        of=of,
        id=document.id,
        state=state_of(document),
        run=run_of(document) if of == "results" else None,
    )
    if of == "runs" and (batch := document.batch) is not None:
        found.state = state_of(document, batch.state_id)
        found.batch, found.batch_key = mark_of(batch), key_of(batch)
        found.batch_name = batch.title
    # The inputs of runs that are outdated already are gone.
    is_current = found.state == state_of(document)
    found.inputs = document.inputs_digest() if is_current else ""
    return found


def find(s: Session, kept: Kept, mark: Mark) -> Document | None:
    """The network of a mark, if it is open: by its id, or else by its name."""
    if mark.is_own:
        return s.document
    others = {d.id: d for d in s.documents if d is not s.document}
    if kept.process == PROCESS and mark.id in others:
        return others[mark.id]
    return next((d for i, d in others.items() if s.names()[i] == mark.name), None)


def has_changed(kept: Kept, mark: Mark, document: Document) -> bool:
    run = run_of(document)
    if mark.of == "results" and (run is not None or mark.run is not None):
        return run != mark.run
    if has_other_inputs(kept, mark, document):
        return True
    batch = document.batch
    if mark.of != "runs" or batch is None:
        return False
    if is_busy(batch) or key_of(batch) != mark.batch_key:
        # A report can have the charts of several sensitivities, one after the other.
        return False
    return document.batch_outdated or mark_of(batch) != mark.batch


def has_other_inputs(kept: Kept, mark: Mark, document: Document) -> bool:
    if kept.process == PROCESS and mark.id == document.id:
        return mark.state != state_of(document)
    # Another session, or another copy of the network, has other states.
    return mark.inputs is not None and mark.inputs != document.inputs_digest()


def gone_names(mark: Mark, document: Document) -> str | None:
    """A component that the sensitivity varied, and that has another name by now."""
    if mark.batch_key is None or mark.batch_key == "workflow":
        return None
    type_, _, _, names, _ = json.loads(mark.batch_key)
    static = document.network.c[type_].static
    known = set(static.index.get_level_values("name"))
    return next((name for name in names or [] if name not in known), None)


def missing_for(mark: Mark, document: Document | None) -> str:
    """What has to be done before a block can be renewed."""
    if document is None:
        return f"Open {mark.name} to update it."
    if mark.of != "runs":
        return ""
    if (gone := gone_names(mark, document)) is not None:
        return f"There is no {gone} any more. Delete this and add a new one."
    batch = document.batch
    is_workflow = mark.batch_key == "workflow"
    what = "workflow" if is_workflow else f"sensitivity of {mark.batch_name}"
    where = "" if mark.is_own else f" of {mark.name}"
    is_same = batch is not None and key_of(batch) == mark.batch_key
    if batch is not None and is_same and is_busy(batch):
        return f"The {what}{where} still runs. Update it after that."
    if batch is None or not is_same or not batch.solved or document.batch_outdated:
        return f"Run the {what}{where} again to update it."
    return ""


@contextmanager
def own_results(s: Session) -> Iterator[None]:
    """Networks stand for themselves, and not for the run that the views show."""
    before = s.cases
    s.cases = before.model_copy(update={"runs": []})
    try:
        yield
    finally:
        s.cases = before


def freshness(s: Session, kept: Kept) -> Freshness:
    found = [(mark, find(s, kept, mark)) for mark in kept.marks]
    names = s.names()
    return {
        "networks": [mark.name if d is None else names[d.id] for mark, d in found],
        "ids": [None if d is None else d.id for _, d in found],
        "is_outdated": any(d and has_changed(kept, mark, d) for mark, d in found),
        "missing": next((text for m, d in found if (text := missing_for(m, d))), ""),
    }


def require(s: Session, kept: Kept) -> list[int]:
    """The ids of its networks, to ask them again."""
    found = freshness(s, kept)
    if found["missing"]:
        raise ActionError(found["missing"])
    return [id_ for id_ in found["ids"] if id_ is not None]
