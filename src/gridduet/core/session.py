"""The one shared state: the open networks, what is shown of them, and the log."""

import math
import os
import threading
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from itertools import count
from operator import itemgetter
from pathlib import Path
from typing import Any, Literal, TypedDict, cast, overload
from uuid import uuid4

import pypsa

from gridduet.core import grid, groups, kept, parts
from gridduet.core import selection as selecting
from gridduet.core import sweep as sweeping
from gridduet.core import workflow as flows
from gridduet.core.batch import Batch, OneRun
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.document import (
    UNDO_STEPS,
    Document,
    PreviousRun,
    Saving,
    Shown,
    Status,
    UndoStep,
)
from gridduet.core.example import build_example
from gridduet.core.grid import ActionError, Amount, Json
from gridduet.core.groups import Member
from gridduet.core.model import ChatContext, ChatModel, Clearing, ModelState
from gridduet.core.parts import Cases, Parts, ShownCases
from gridduet.core.pathways import Opened, Pathway, pathways_of
from gridduet.core.proposal import Decision, Proposal, ProposalInfo
from gridduet.core.runs import (
    Actor,
    Event,
    Run,
    RunKind,
    RunProcess,
    Step,
    StepPlan,
)
from gridduet.core.selection import Selected, SelectedGroup, Selection
from gridduet.core.sweep import Setup, Sweep, SweepInfo
from gridduet.core.workflow import WorkflowInfo, WorkflowRuns

REQUESTS = 10
NOTES = "pypsa_gui"  # The old name of the app. Saved networks have it.
"""Where a network file has the notes, in the meta data of the network."""
RUN = "run"
"""Among the notes in a file: the run that its results are from."""
LOG_ENTRIES = 1000
MOST_CASES = 60
"""More of them would fit into no chart."""

Outcome = Literal["done", "proposed", "waiting", "denied", "failed"]


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class LogEntry:
    id: int
    time: str
    actor: Actor
    action: str
    outcome: Outcome
    summary: str
    network: int


@dataclass
class Pending:
    id: str
    time: str
    actor: Actor
    action: str
    arguments: Json
    reason: str
    network: int
    """The one that was shown when it was asked. It is about that one."""


class Snapshots(TypedDict):
    count: int
    first: str
    last: str


class NetworkInfo(TypedDict):
    id: int
    """Changes when another network is opened, but not when this one is edited."""
    name: str
    path: str | None
    unsaved_changes: bool
    saving: bool
    """Its file is being written. Changes since then are not in it."""
    saves_runs: bool
    """Its file gets the results of the last sensitivity or workflow, too. The argument
    `runs` of save_network changes it."""
    runs_to_save: int
    """How many there are for its file."""
    unread_runs: str | None
    """Why the runs in its file could not be read. The next save replaces them."""
    counts: dict[ComponentType, int]
    other_components: dict[str, int]
    snapshots: Snapshots


class OpenNetwork(TypedDict):
    id: int
    name: str
    """Like the name of the network, but no two are the same."""
    path: str | None
    state_id: int
    """Changes with its inputs."""
    results_id: int
    """Changes with its results."""
    unsaved_changes: bool
    status: Status
    """Whether it has results, and whether these are up to date."""
    has_proposal: bool
    currency: str | None
    scenarios: list[str]
    periods: list[int]
    year: int | None
    """That the whole network stands for, if it has no periods. Its name tells it, or
    set_pathways."""
    pathway: str
    """What is the same in the networks of other years, such as `early` of early_2030.
    """


class ResultsInfo(TypedDict):
    id: int
    """Changes with each run, each opened network and each shown part, but not when
    a network is edited."""
    objective: Amount
    outdated: bool
    snapshots: Snapshots
    scenarios: list[str]
    periods: list[int]
    run: str | None
    """The run of the sensitivity or the workflow that all results show. None for those
    of the network itself."""
    scenario: str | None
    """The one that all results show, like the period."""
    period: int | None
    cases: ShownCases
    """What the statistics of the results compare."""


class Download(TypedDict):
    name: str
    status: Literal["downloading", "opening", "failed"]
    progress: float
    """From 0 to 1."""
    problem: str | None


class SaveProblem(TypedDict):
    id: int
    """Tells it from others with the same text."""
    network: int
    path: str
    problem: str


class ViewRequest(TypedDict):
    """What the agent wants the views of the human to show."""

    id: int
    """Rises with each request."""
    action: str
    """The action that asked for it. The views get all of its arguments."""
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ViewLink:
    """A link in an answer of the agent, with all that its steps leave out."""

    steps: list[Json]
    """Actions that only change the views, with their arguments."""
    network: int
    cases: Cases
    scenario: str | None
    period: int | None
    chosen: Selection
    charted: Selection | None
    is_selection: bool
    """Whether it says itself what to select."""
    seen: list[dict[str, set[Any]]]
    """For each step, the networks, runs, scenarios and periods that it showed."""
    shows: str = ""

    def renamed(self, change: selecting.Rename) -> "ViewLink":
        chosen, charted = deepcopy((self.chosen, self.charted))
        for each in (chosen, charted):
            if each is not None:
                selecting.rename(each, change)
        steps = [
            step | {"arguments": rename_arguments(step["arguments"], change)}
            for step in self.steps
        ]
        return replace(self, steps=steps, chosen=chosen, charted=charted)


def rename_arguments(arguments: Json, change: selecting.Rename) -> Json:
    """Follow a new name in what an action shows, also if it is the label of a group."""
    kind, name, new_name = change

    def new(labels: Any) -> Any:
        if not isinstance(labels, list):
            return labels
        return [new_name if label == name else label for label in labels]

    found: Json = selecting.rename_in(arguments, change)
    if isinstance(where := found.get("where"), dict):
        found["where"] = {
            key: new(labels) if kind in (group, groups.BUILT_IN.get(group)) else labels
            for key, labels in where.items()
            # What is left out follows, too.
            for group in [key.removeprefix("not ")]
        }
    if kind == "Carrier" and "carriers" in found:
        found["carriers"] = new(found["carriers"])
    if kind == groups.COMPOSITE and "open_composites" in found:
        found["open_composites"] = new(found["open_composites"])
    return found


class SessionState(TypedDict):
    state_id: int
    network: NetworkInfo
    """The one that is shown. All tools work on it."""
    networks: list[OpenNetwork]
    """All that are open, in the order in which the human sees them."""
    workspace: str
    downloads: dict[str, Download]
    """The presets that are being opened, by their id, and those that failed. One that
    is open is in `networks` instead."""
    save_problem: SaveProblem | None
    """The last file that could not be written, until its network is saved."""
    parts: Parts
    selection: list[Selected]
    selected_groups: list[SelectedGroup]
    """The groups and composites that were picked as a whole."""
    selected_components: list[Selected]
    """The components that were picked one by one."""
    charted: Selection | None
    """What the statistics keep showing after a click on a chart has selected something.
    By default they show the selection."""
    optimization: Run | None
    sensitivity: SweepInfo | None
    """The last batch of runs, if it was one."""
    workflow: WorkflowInfo | None
    """The last batch of runs, if it was one. Its stages are in get_workflow."""
    results: ResultsInfo | None
    waiting_for_confirmation: list[Pending]
    chat_model: ModelState
    chat_context: ChatContext | None
    """None until the chat has an answer. The page gets newer ones with the chat."""
    preview: bool
    """The changes of the agent wait as a proposal until the human applies them."""
    proposal: ProposalInfo | None
    notes_id: int
    """Changes with what features keep beside the network, such as the report."""
    currency: str | None
    """Of all costs and prices, such as EUR. None if nobody has said it."""
    view_requests: list[ViewRequest]
    """The last ones. A page follows those that are newer than itself."""
    view: dict[str, Any]
    """What the human sees now, in the words of the actions that show it. Empty if the
    GUI is closed."""
    next_undo: str | None
    next_redo: str | None
    log: list[LogEntry]


@dataclass
class Before:
    """What a rename changes beside the network, to go back if the action fails."""

    chosen: Selection
    charted: Selection | None
    notes: Json
    note_steps: dict[str, deque[Any]]
    notes_id: int
    links: list[ViewLink]
    batch: Batch | None
    batch_ran: Any
    """What `batch` runs. It can wait for its start."""


def same(one: float | None, other: float | None) -> bool:
    return one is not None and other is not None and math.isclose(one, other)


def require_runs(documents: Sequence[Document], cases: Cases) -> None:
    """Each run must have a solution in one of the networks."""
    known = dict.fromkeys(name for d in documents for name in d.runs)
    for name in cases.runs:
        if name not in known:
            others = ", ".join(known) or "none, see run_sensitivity and run_workflow"
            raise ActionError(f"There is no solved run '{name}'. Those are: {others}.")


def shown_cases(cases: Cases) -> ShownCases:
    return cast(ShownCases, cases.model_dump())


def require_cases(networks: Sequence[pypsa.Network], cases: Cases) -> None:
    """Each scenario and period must be in one of the networks."""
    for name in cases.scenarios:
        if not any(n.has_scenarios and name in n.scenarios for n in networks):
            raise ActionError(f"There is no scenario '{name}'.")
    for year in cases.periods:
        if not any(n.has_periods and year in n.periods for n in networks):
            raise ActionError(f"There is no investment period {year}.")
    if cases.expected and not any(n.has_scenarios for n in networks):
        raise ActionError("There are no scenarios.")
    if cases.total and not any(n.has_periods for n in networks):
        raise ActionError("There are no investment periods.")


def require_few(cases: Cases) -> None:
    require_few_cases(
        math.prod(max(1, number) for number in parts.count(cases).values())
    )


def require_few_cases(count: int) -> None:
    if count > MOST_CASES:
        raise ActionError(f"Compare at most {MOST_CASES} cases at once, not {count}.")


def snapshots(n: pypsa.Network) -> Snapshots:
    return {
        "count": len(n.snapshots),
        "first": grid.snapshot_label(n.snapshots[0]),
        "last": grid.snapshot_label(n.snapshots[-1]),
    }


class Of[T]:
    """An attribute of the shown network, as if the session had it.

    Most features work with one network and need not know that there are more.
    """

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name

    @overload
    def __get__(self, session: None, owner: type) -> "Of[T]": ...
    @overload
    def __get__(self, session: "Session", owner: type) -> T: ...
    def __get__(self, session: "Session | None", owner: type) -> "T | Of[T]":
        if session is None:
            return self
        return cast(T, getattr(session.document, self.name))

    def __set__(self, session: "Session", value: T) -> None:
        setattr(session.document, self.name, value)


@dataclass
class Session:
    workspace: Path
    actor: Actor = "human"
    model: ChatModel = field(default_factory=ChatModel)
    chat_context: ChatContext | None = None
    clearing: tuple[Clearing, Actor] | None = None
    """What the chat has yet to do for clear_chat, and who wants it."""
    chosen: Selection = field(default_factory=selecting.nothing)
    charted: Selection | None = None
    renames: list[selecting.Rename] = field(default_factory=list)
    """Those of the action that runs now."""
    log: deque[LogEntry] = field(default_factory=lambda: deque(maxlen=LOG_ENTRIES))
    pending: dict[str, Pending] = field(default_factory=dict)
    preview: bool = False
    decision: Decision | None = None
    """The last one about a proposal."""
    view_requests: deque[ViewRequest] = field(
        default_factory=lambda: deque(maxlen=REQUESTS)
    )
    view: dict[str, Any] = field(default_factory=dict)
    links: list[ViewLink] = field(default_factory=list)
    scenario: str | None = None
    """What the human or the agent has chosen last. It may not exist any more, or only
    in another network."""
    period: int | None = None
    cases: Cases = field(default_factory=Cases)
    """What the statistics compare. Empty lists stand for what is shown."""
    known_to_agent: int | None = None
    """The network that was shown when the agent looked last."""
    downloads: dict[str, Download] = field(default_factory=dict)
    is_stopping: bool = False
    download_stops: dict[str, threading.Event] = field(default_factory=dict)
    """Set one to end that download."""
    writing: dict[Path, Saving] = field(default_factory=dict)
    """The files that are not complete yet, also those of networks that are closed."""
    save_problem: SaveProblem | None = None
    lock: threading.RLock = field(default_factory=threading.RLock)
    listeners: list[Callable[[], None]] = field(default_factory=list)

    network = Of[pypsa.Network]()
    state_id = Of[int]()
    path = Of[str | None]()
    undo_steps = Of[deque[UndoStep]]()
    redo_steps = Of[list[UndoStep]]()
    proposal = Of[Proposal | None]()
    run = Of[Run | None]()
    solved = Of[pypsa.Network | None]()
    results_state_id = Of[int | None]()
    results_id = Of[int]()
    run_key = Of[str | None]()
    step_results = Of[dict[str, pypsa.Network]]()
    notes = Of[Json]()
    note_steps = Of[dict[str, deque[Any]]]()
    notes_id = Of[int]()

    def __post_init__(self) -> None:
        self.workspace = self.workspace.resolve()
        self._state_ids = count(1)
        self._log_ids = count(1)
        self._run_ids = count(1)
        self._request_ids = count(1)
        self._proposal_ids = count(1)
        self._network_ids = count(1)
        self._results_ids = count(1)
        self._notes_ids = count(1)
        self._problem_ids = count(1)
        self._batch_ids = count(1)
        self._last_saving: Saving | None = None
        self.document = self._as_document(build_example(), None)
        self.document.is_start = True
        self.documents = [self.document]

    @property
    def inputs(self) -> pypsa.Network:
        """The network in the shown scenario, only to read."""
        return self.document.inputs_of(self.shown_in(self.network)[0], None)

    @property
    def period_inputs(self) -> pypsa.Network:
        """The inputs in the shown investment period, only to read."""
        return self.document.inputs_of(*self.shown_in(self.network))

    def members(self, group: str) -> groups.Members:
        """The components of each label in the shown scenario, only to read."""
        return self.document.members(group, self.shown_in(self.network)[0])

    @property
    def results(self) -> pypsa.Network | None:
        """The results of the shown run, scenario and period."""
        n = self.shown_solved(self.document)
        return None if n is None else self.shown_results(n)

    def shown_run(self, document: Document) -> str | None:
        """The run of the batch that the views show, or None for its own results.

        Without results of its own, there is always one if any was solved.
        """
        solved = document.runs
        chosen = next((name for name in self.cases.runs if name in solved), None)
        if chosen is not None or document.solved is not None or not solved:
            return chosen
        now = document.batch.now if document.batch else None
        return now if now in solved else next(iter(solved))

    def shown_solved(self, document: Document) -> pypsa.Network | None:
        """The results that the views show, with all scenarios and periods."""
        return document.results_in(self.shown_run(document))

    def shown_results(self, n: pypsa.Network) -> pypsa.Network:
        return self.document.results_of(n, *self.shown_in(n))

    def compared_in(
        self, networks: Mapping[int, pypsa.Network], cases: Cases | None = None
    ) -> Cases:
        """What to compare, by default what the statistics show.

        `networks` are those that can be compared, by their id. The shown one counts if
        no others are chosen.
        """
        wanted = cases or self.cases
        ids = [i for i in dict.fromkeys(wanted.networks) if i in networks]
        if not ids:
            shown = self.document.id
            ids = [shown] if shown in networks else list(networks)[:1]
        chosen = [networks[i] for i in ids]
        found = parts.fit(chosen, wanted, [self.shown_in(n) for n in chosen])
        found.networks = ids
        found.runs = self._runs_in(ids, wanted.runs)
        if wanted.difference == "run" and len(found.runs) > 1:
            found.difference = "run"
        if wanted.difference == "network" and len(ids) > 1:
            found.difference = "network"
        if len(ids) > 1:
            found.reference = self.reference_of(ids, wanted.reference)
        return found

    def _runs_in(self, ids: Sequence[int], wanted: Sequence[str]) -> list[str]:
        """The wanted ones that these networks have, or those that are shown."""
        used = [d for d in self.documents if d.id in ids]
        known = {name for d in used for name in d.runs}
        found = [name for name in dict.fromkeys(wanted) if name in known]
        if not found:
            shown = {d.id: self.shown_run(d) for d in used}
            found = [run for i in ids if (run := shown[i]) is not None]
        return list(dict.fromkeys(found))

    def reference_of(self, ids: Sequence[int], wanted: int | None = None) -> int:
        """Which of these networks the others are compared with."""
        if wanted is not None and wanted in ids:
            return wanted
        # A network without results is no reference for those that have some.
        known = {d.id: d for d in self.documents}
        ids = [i for i in ids if self.shown_solved(known[i]) is not None] or ids
        return next((i for i in known[ids[0]].baselines if i in ids), ids[0])

    def shown_in(self, n: pypsa.Network) -> Shown:
        """The chosen scenario and period, or the first ones if they do not exist."""
        scenario = period = None
        # What is left of the comparison goes first, so that its reference is shown.
        if n.has_scenarios:
            names = [self.scenario, *self.cases.scenarios, str(n.scenarios[0])]
            scenario = next(name for name in names if name in n.scenarios)
        if n.has_periods:
            years = [self.period, *self.cases.periods, int(n.periods[0])]
            period = next(year for year in years if year in n.periods)
        return scenario, period

    @property
    def dirty(self) -> bool:
        return self.document.dirty

    @property
    def results_outdated(self) -> bool:
        return self.document.results_outdated

    def names(self) -> dict[int, str]:
        """What to call the open networks, so that no two have the same name."""
        plain = {
            d.id: d.name or (Path(d.path).stem if d.path else "Unnamed network")
            for d in self.documents
        }
        found: dict[int, str] = {}
        for d in self.documents:
            name = plain[d.id]
            if list(plain.values()).count(name) > 1 and d.path:
                name = f"{name} ({d.path})"
            unique, number = name, 1
            while unique in found.values():
                number += 1
                unique = f"{name} ({number})"
            found[d.id] = unique
        return found

    def require_network(self, id_: int) -> Document:
        for document in self.documents:
            if document.id == id_:
                return document
        known = ", ".join(f"{k} ('{name}')" for k, name in self.names().items())
        raise ActionError(f"There is no open network {id_}. Choose from {known}.")

    def forget_shown_results(self) -> None:
        """The views read the results again, because they show another part of them."""
        for document in self.documents:
            document.results_id = next(self._results_ids)

    def record(self, action: str, outcome: Outcome, summary: str) -> None:
        entry = LogEntry(
            next(self._log_ids),
            now(),
            self.actor,
            action,
            outcome,
            summary,
            self.document.id,
        )
        self.log.append(entry)

    def show(self, action: str, **arguments: Any) -> ViewRequest:
        """Ask the views of the human to show something."""
        request: ViewRequest = {
            "id": next(self._request_ids),
            "action": action,
            "arguments": arguments,
        }
        self.view_requests.append(request)
        return request

    def publish(self) -> None:
        for listener in list(self.listeners):
            listener()

    def pathways(self) -> dict[int, Pathway]:
        """The year and the pathway that each open network stands for."""
        known = [Opened(d.notes, d.name, d.path, d.network) for d in self.documents]
        found = pathways_of(known)
        return {d.id: each for d, each in zip(self.documents, found, strict=True)}

    def note_on(self, document: Document, name: str, value: Any) -> None:
        """Keep something beside one of the open networks, without undo."""
        document.notes = {**document.notes, name: value}
        document.notes_id = next(self._notes_ids)

    def note(self, name: str, value: Any) -> None:
        """Keep something beside the network. It has to fit into JSON."""
        steps = self.note_steps.setdefault(name, deque(maxlen=UNDO_STEPS))
        steps.append(self.notes.get(name))
        self.notes = {**self.notes, name: value}
        self.notes_id = next(self._notes_ids)

    def undo_note(self, name: str) -> None:
        """Take back the last change of a note. Undo of the network leaves it alone."""
        steps = self.note_steps.get(name)
        if not steps:
            raise ActionError(f"There is nothing to undo in the {name}.")
        self.notes = {**self.notes, name: steps.pop()}
        self.notes_id = next(self._notes_ids)

    def save(self, file: Path) -> Saving:
        """Write the network with its notes, and its results if they are up to date.

        The runs of the last batch belong to it, unless the document says otherwise.

        A thread writes a copy, so that a large network keeps nobody waiting. Needs
        the lock.
        """
        document = self.document
        current = self.solved if not self.results_outdated else None
        n = self.network if current is None else current
        n = parts.copy_network(n)
        n.name = document.name
        batch = document.batch_to_save if document.saves_runs else None
        if self.notes or batch is not None:
            run = {} if current is None else {RUN: self.run_key}
            n.meta = {**n.meta, NOTES: self.notes | run}
        run_key = None if current is None else self.run_key
        about, solved = None, {}
        if batch is not None:
            outdated = document.has_other_inputs(batch)
            about, solved = kept.describe(batch, outdated), batch.solved
        saving = Saving(
            document.id,
            document.version,
            run_key,
            None if batch is None else document.batch_version,
            batch is None and document.batch_to_save is not None,
        )
        # One after the other, so that the last one is what the file has in the end. The
        # interpreter waits for it at its end, so that no file is lost.
        threading.Thread(
            target=self._write,
            args=(
                n,
                about,
                solved,
                file,
                document,
                saving,
                self._last_saving,
                self.actor,
            ),
        ).start()
        # It cannot end before this, as that needs the lock.
        document.saving = self.writing[file] = self._last_saving = saving
        document.path = str(file.relative_to(self.workspace))
        return saving

    def _write(
        self,
        n: pypsa.Network,
        about: kept.About | None,
        solved: dict[str, pypsa.Network],
        file: Path,
        document: Document,
        saving: Saving,
        before: Saving | None,
        actor: Actor,
    ) -> None:
        if before is not None:
            before.done.wait()
        partial = file.with_name(f".{file.stem}.partial.nc")
        try:
            try:
                written = parts.save(n, partial)
                if about is not None:
                    kept.write(partial, written, about, solved)
                os.replace(partial, file)
            finally:
                partial.unlink(missing_ok=True)
        except Exception as error:
            saving.problem = str(error) or type(error).__name__
        try:
            with self.lock:
                self._end_save(file, document, saving, actor)
        finally:
            saving.done.set()
        self.publish()

    def _end_save(
        self, file: Path, document: Document, saving: Saving, actor: Actor
    ) -> None:
        path = str(file.relative_to(self.workspace))
        if self.writing[file] is saving:
            del self.writing[file]
        is_last = document.saving is saving
        if is_last:
            document.saving = None
        problem = self.save_problem
        if saving.problem is None:
            document.saved, document.saved_run = saving.version, saving.run
            document.saved_batch = saving.batch
            document.unread_runs = None
            document.written_path = path
            still_open = {d.id for d in self.documents if d is not document}
            if problem is not None and problem["network"] not in still_open:
                self.save_problem = None
        else:
            if is_last:
                document.path = document.written_path
            self.save_problem = {
                "id": next(self._problem_ids),
                "network": document.id,
                "path": path,
                "problem": saving.problem,
            }
        shown, by = self.document, self.actor
        self.document, self.actor = document, actor
        why = f": {saving.problem}" if saving.problem else ""
        without = ", without the runs" if saving.leaves_out_runs else ""
        self.record(
            "save_network",
            "failed" if why else "done",
            f"Save as '{path}'{without}{why}",
        )
        self.document, self.actor = shown, by

    def mark_changed(self, same_as: int | None = None) -> None:
        """With `same_as`, the results of that state count for the new one as well."""
        self.state_id = next(self._state_ids)
        if same_as is not None:
            self.document.note_same_inputs(self.state_id, same_as)

    def carry_shapes(self, document: Document) -> None:
        if document.carry_shapes():
            # Views that group by the labels have to load again.
            document.results_id = next(self._results_ids)

    @property
    def selection(self) -> list[Selected]:
        """All selected components."""
        return self.chosen["selection"]

    def choose(
        self,
        components: Iterable[Member] = (),
        labels: Iterable[selecting.Label] = (),
        mode: selecting.Mode = "replace",
        keep_charts: bool = False,
    ) -> None:
        """Select components and groups. Statistics follow, unless they shall stay."""
        if not keep_charts:
            self.charted = None
        elif self.charted is None:
            self.charted = deepcopy(self.chosen)
            if mode == "toggle":
                # What a chart shows is no part of what is picked in it.
                mode = "replace"
        self.chosen = selecting.change(
            self.network, self.chosen, labels, components, mode
        )

    def shown_in_charts(self) -> Selection:
        """What the statistics show."""
        return self.charted or self.chosen

    def before_renames(self) -> Before:
        """Keep it safe from an action that may rename what is selected."""
        batch = self.document.batch
        return Before(
            deepcopy(self.chosen),
            deepcopy(self.charted),
            self.notes,
            self.note_steps,
            self.notes_id,
            self.links,
            batch,
            None if batch is None else batch.what,
        )

    def go_back(self, to: Before) -> None:
        self.chosen, self.charted = to.chosen, to.charted
        self.notes, self.note_steps = to.notes, to.note_steps
        self.notes_id = to.notes_id
        self.links = to.links
        if to.batch is not None:
            to.batch.what = to.batch_ran

    def follow_renames(self, renames: list[selecting.Rename]) -> None:
        """Keep selected what an action has renamed, and mentioned in the notes."""
        self.renames = [*self.renames, *renames]
        if self.document.is_queued and self.document.run_is_batch:
            assert self.document.batch is not None
            for change in renames:
                self.document.batch.rename(*change)
        for change in renames:
            for chosen in (self.chosen, self.charted):
                if chosen is not None:
                    selecting.rename(chosen, change)
            self.links = [
                link.renamed(change) if link.network == self.document.id else link
                for link in self.links
            ]
            renamed = selecting.rename_in(self.notes, change)
            if renamed != self.notes:
                self.notes = renamed
                self.notes_id = next(self._notes_ids)
            self.note_steps = {
                name: deque(selecting.rename_in(list(steps), change), steps.maxlen)
                for name, steps in self.note_steps.items()
            }

    def prune_selection(self) -> None:
        self.chosen = selecting.follow(self.network, self.chosen)
        if self.charted is not None:
            self.charted = selecting.follow(self.network, self.charted)

    def start_proposal(self) -> Proposal:
        self.proposal = Proposal(
            next(self._proposal_ids),
            self.state_id,
            parts.copy_network(self.network),
            self.state_id,
        )
        return self.proposal

    def decide(self, applied: bool) -> Proposal:
        """End the proposal. The caller puts its network in place."""
        proposal = self.proposal
        if proposal is None:
            raise ActionError("The agent proposes no changes.")
        self.decision = Decision(
            proposal.id,
            applied,
            proposal.then,
            proposal.dropped,
            proposal.left_out,
            self.actor,
        )
        self.proposal = None
        self.forget_apply()
        return proposal

    def forget_apply(self) -> None:
        """Drop the question to apply a proposal, because that has changed or ended."""
        self.pending = {
            id_: pending
            for id_, pending in self.pending.items()
            if pending.action != "apply_proposal" or pending.network != self.document.id
        }

    @contextmanager
    def on_draft(self, proposal: Proposal) -> Iterator[None]:
        """Let actions work on the network of a proposal. Needs the lock."""
        real = self.network, self.state_id
        self.network, self.state_id = proposal.network, proposal.state_id
        try:
            yield
        finally:
            proposal.network, proposal.state_id = self.network, self.state_id
            self.network, self.state_id = real

    def _as_document(
        self, network: pypsa.Network, path: str | None, runs: kept.Kept | None = None
    ) -> Document:
        """A network with the notes, results and runs that it brings."""
        notes = network.meta.get(NOTES)
        notes = dict(notes) if isinstance(notes, dict) else {}
        run = notes.pop(RUN, None)
        network.meta = {k: v for k, v in network.meta.items() if k != NOTES}
        solved = network if network.is_solved else None
        document = Document(
            next(self._network_ids),
            network if solved is None else parts.copy_network(network),
            next(self._state_ids),
            name=network.name,
            path=path,
            solved=solved,
            results_id=next(self._results_ids),
            run_key=run if isinstance(run, str) else uuid4().hex[:12],
            notes=notes,
            notes_id=next(self._notes_ids),
        )
        if solved is not None:
            grid.drop_results(document.network)
            document.results_state_id = document.state_id
            document.saved_run = document.run_key
        if runs is not None:
            # No other state is like the one of runs that are outdated already.
            is_old = runs.about.outdated
            state_id = next(self._state_ids) if is_old else document.state_id
            document.batch = runs.batch(next(self._batch_ids), state_id)
            document.saved_batch = document.batch_version
        document.saved = document.version
        return document

    def add_network(
        self, network: pypsa.Network, path: str | None, runs: kept.Kept | None = None
    ) -> Document:
        """Open a network beside the others and show it.

        The example of the start goes, unless someone has done something with it.
        """
        if self.document.is_untouched:
            return self.replace_network(network, path, runs)
        document = self._as_document(network, path, runs)
        self.documents.append(document)
        self._start_with(document)
        return document

    def add_behind(self, network: pypsa.Network) -> Document:
        """Open a network beside the others, and go on showing the same one."""
        document = self._as_document(network, None)
        self.documents.append(document)
        return document

    def replace_network(
        self, network: pypsa.Network, path: str | None, runs: kept.Kept | None = None
    ) -> Document:
        """Open a network in the place of the shown one."""
        old, document = self.document, self._as_document(network, path, runs)
        self.documents[self.documents.index(old)] = document
        self._end(old)
        self._start_with(document)
        return document

    def _start_with(self, document: Document) -> None:
        """Show a network that was just opened, with no choices from another one."""
        self.chosen, self.charted = selecting.nothing(), None
        self.cases = Cases()
        self.show_network(document)

    def copy_shown(
        self,
        name: str,
        as_solved: bool = False,
        as_previous: bool = False,
        of_run: str | None = None,
    ) -> Document:
        """Another network like the shown one, or like it was in its last run.

        With `as_previous`, it is like in the run before that one, and with `of_run`
        like in that run of the batch.
        """
        old = self.document
        as_solved = as_solved or as_previous or of_run is not None
        run = (
            PreviousRun(old.solved, old.run_key, old.solved_at) if old.solved else None
        )
        if as_previous:
            run = old.previous
        if of_run is not None and old.batch is not None:
            one = next(one for one in old.batch.runs if one.name == of_run)
            run = PreviousRun(old.runs[of_run], uuid4().hex[:12], one.solved_at)
        n = run.solved if as_solved and run is not None else old.network
        document = Document(
            next(self._network_ids),
            parts.copy_network(n),
            next(self._state_ids),
            name=name,
            solved=run.solved if run else None,
            results_id=next(self._results_ids),
            run_key=run.run_key if run else None,
            solved_at=run.solved_at if run else None,
            step_results={} if as_previous or of_run else dict(old.step_results),
            notes=old.notes,
            notes_id=next(self._notes_ids),
        )
        if as_solved:
            grid.drop_results(document.network)
        document.network.name = name
        if run is not None and (as_solved or not old.results_outdated):
            document.results_state_id = document.state_id
        if as_solved and of_run is None:
            old.baselines.insert(0, document.id)
        else:
            document.baselines = [old.id, *old.baselines]
        self.documents.insert(self.documents.index(old) + 1, document)
        return document

    def with_run(self, run_key: str | None) -> int | None:
        """The other open network that has the results of this run."""
        found = (d.id for d in self.documents if d.run_key == run_key)
        return next((id_ for id_ in found if id_ != self.document.id), None)

    def show_network(self, document: Document) -> None:
        """All views and tools work on this one from now on."""
        if document is self.document:
            return
        self.document = document
        if document.id not in self.cases.networks:
            self.cases = self.cases.model_copy(
                update={"networks": [], "difference": self._other_difference()}
            )
        self.prune_selection()

    def _other_difference(
        self, gone: parts.Dimension = "network"
    ) -> parts.Dimension | None:
        difference = self.cases.difference
        return None if difference == gone else difference

    def close_network(self, document: Document) -> None:
        if len(self.documents) == 1:
            raise ActionError("This is the only open network. Open another one first.")
        at = self.documents.index(document)
        # The next one that it was compared with.
        compared = [i for i in self.cases.networks if i != document.id]
        self.documents.remove(document)
        self._end(document)
        if document is self.document:
            beside = self.documents[max(0, at - 1)]
            self.show_network(self.require_network(compared[0]) if compared else beside)

    def _end(self, document: Document) -> None:
        """Leave nothing behind of a network that is closed."""
        if self.save_problem and self.save_problem["network"] == document.id:
            self.save_problem = None
        if document.proposal is not None:
            self.decision = Decision(
                document.proposal.id,
                False,
                document.proposal.then,
                document.proposal.dropped,
                document.proposal.left_out,
                self.actor,
            )
            document.proposal = None
        self.pending = {
            id_: pending
            for id_, pending in self.pending.items()
            if pending.network != document.id
        }
        document.stop_run()
        document.run = None
        self._start_next()
        left = [i for i in self.cases.networks if i != document.id]
        is_gone = self.cases.difference == "network" and len(left) < 2
        reference = self.cases.reference
        self.cases = self.cases.model_copy(
            update={
                "networks": left if len(left) > 1 else [],
                "difference": None if is_gone else self.cases.difference,
                "reference": None if reference == document.id else reference,
            }
        )

    @contextmanager
    def at(self, id_: int) -> Iterator[None]:
        """Work on another network without showing it. Needs the lock."""
        shown = self.document
        # A rename there changes them in place.
        chosen = deepcopy((self.chosen, self.charted))
        document = self.require_network(id_)
        self.document = document
        try:
            yield
        finally:
            if document is not shown and self.document is document:
                self.document = shown
                self.chosen, self.charted = chosen

    def file(self, path: str, suffix: str = ".nc") -> Path:
        target = (self.workspace / path).resolve()
        if not target.is_relative_to(self.workspace):
            raise ActionError("The file must be inside the workspace folder.")
        if target.suffix != suffix:
            raise ActionError(f"The file name must end in '{suffix}'.")
        return target

    def start_sweep(self, setup: Setup, options: Json) -> Run:
        """Optimize once for each value, and keep all results beside the network."""
        n = self.network
        plan = [
            StepPlan(
                "sensitivity",
                sweeping.name_of(setup.change, value),
                {**asdict(setup), "values": [value], **options},
                apart=True,
            )
            for value in setup.values
        ]
        return self._start_batch(
            plan,
            Sweep,
            title=sweeping.title(n, setup),
            now=sweeping.run_now(n, setup),
            setup=setup,
            unit=sweeping.unit(n, setup),
        )

    def start_workflow(self, options: Json) -> Run:
        """Run all stages, and keep the results of each one beside the network."""
        stages = flows.read(self.notes)
        first = flows.check(self.network, stages).stages[0]
        return self._start_batch(
            flows.plan(stages, options),
            WorkflowRuns,
            title="Stage",
            now=first.name if flows.is_plain(first) else None,
            stages=stages,
            options=options,
        )

    def _start_batch(self, plan: list[StepPlan], of: type[Batch], **what: Any) -> Run:
        document = self.document
        run = self.start_run(plan, of.kind)
        run.batch = next(self._batch_ids)
        if run.status == "failed":
            return run
        shown, before = self.shown_run(document), document.batch
        document.batch = of(
            **what,
            id=run.batch,
            state_id=document.state_id,
            runs=[OneRun(step.name, step) for step in run.steps],
            before=before if run.status == "queued" else None,
        )
        # What was chosen are runs of the batch before.
        self._show_no_runs()
        if shown is not None:
            # The results of the batch before are gone, or wait with it.
            document.results_id = next(self._results_ids)
        return run

    def start_run(self, plan: list[StepPlan], kind: RunKind = "optimization") -> Run:
        """Start it now, or when those of the other networks have ended."""
        document = self.document
        if document.is_running or document.is_queued:
            raise ActionError("An optimization is running already.")
        steps = [Step(planned.name) for planned in plan]
        run = Run(next(self._run_ids), self.actor, document.state_id, now(), steps)
        run.kind = kind
        run.status = "queued"
        document.run, document.plan = run, plan
        self._start_next()
        return run

    def _start_next(self) -> None:
        """One at a time, because each may need most of the memory."""
        queued = [(d.run.id, d, d.run) for d in self.documents if d.run and d.is_queued]
        queued.sort(key=itemgetter(0))
        for _, document, run in queued:
            if self.is_stopping or any(d.is_running for d in self.documents):
                break
            try:
                self._start(document, run)
            except Exception as error:
                # The next one may need less memory.
                document.process, document.solver_log = None, ""
                run.status, run.finished = "failed", now()
                why = "" if isinstance(error, ActionError) else type(error).__name__
                run.message = f"It could not start. {why and f'{why}: '}{error}"
                self._forget_waiting_batch(document, run)
        # Each one that still waits says for how long.
        running = [d for d in self.documents if d.is_running]
        waiting = [run for _, _, run in queued if run.status == "queued"]
        for before, run in enumerate(waiting):
            if running:
                name = self.names()[running[0].id]
                run.message = f"Waits until the optimization of '{name}' has ended."
            if before:
                run.message += f" {before} more before it."

    def _start(self, document: Document, run: Run) -> None:
        if (batch := self._batch_of(document, run)) is not None:
            # The network can have changed while it waited.
            document.plan = batch.start(document.network, document.plan)
            batch.state_id = document.state_id
        document.process = RunProcess(document.network, document.plan)
        if batch is not None:
            batch.before = None
        # Its inputs are those of now.
        run.state_id, run.started = document.state_id, now()
        run.status, run.message = "running", "Optimization is running."
        document.step_results = {}
        threading.Thread(
            target=self._follow_run,
            args=(document, run, document.process),
            daemon=True,
        ).start()

    def cancel_run(self) -> None:
        if self.run is None or self.run.status not in {"queued", "running"}:
            raise ActionError("No optimization is running.")
        if self.run.status == "queued":
            self._forget_waiting_batch(self.document, self.run)
        for step in self.run.steps:
            if step.status == "running":
                step.status, step.message = "cancelled", "Cancelled."
        self.run.status, self.run.message = "cancelled", "Optimization cancelled."
        self.run.finished = now()
        self.document.stop_run()
        if (batch := self._batch_of(self.document, self.run)) is not None:
            left = self._finish_batch(self.document, batch, is_shown=True)
            self.run.message = f"Cancelled. {left}"
        self._start_next()

    def _batch_of(self, document: Document, run: Run) -> Batch | None:
        """The sensitivity or the workflow that this run is for."""
        batch = document.batch
        return batch if batch is not None and batch.id == run.batch else None

    def _forget_waiting_batch(self, document: Document, run: Run) -> None:
        """It never started, so the batch before comes back."""
        if (batch := self._batch_of(document, run)) is not None:
            document.batch = batch.before
            # Shapes and labels can have come meanwhile.
            self.carry_shapes(document)
            document.results_id = next(self._results_ids)

    def _show_no_runs(self) -> None:
        self.cases = self.cases.model_copy(
            update={"runs": [], "difference": self._other_difference("run")}
        )

    def _finish_batch(self, document: Document, batch: Batch, is_shown: bool) -> str:
        """Compare all runs that have a solution, and say how many have.

        If some were chosen while others were still to come, they stay.
        """
        for one in batch.runs:
            if one.step.status in {"waiting", "running"}:
                one.step.status, one.step.message = "cancelled", "Not run."
        solved = list(batch.solved)
        if is_shown and solved and not self.cases.runs:
            first = batch.now if batch.now in solved else solved[0]
            wanted = self.cases.model_copy(
                update={"runs": [first, *(name for name in solved if name != first)]}
            )
            try:
                require_few(wanted)
            except ActionError:
                wanted.runs = [first]
            self.cases = wanted
        document.results_id = next(self._results_ids)
        failed = sum(one.step.status == "failed" for one in batch.runs)
        every = f"All {len(solved)} solved."
        without = f", {failed} without a solution" if failed else ""
        return (
            every
            if len(solved) == len(batch.runs)
            else f"{len(solved)} of {len(batch.runs)} solved{without}."
        )

    def solver_log(self) -> str:
        """What the solver has printed in the last run, also while it runs."""
        process = self.document.process
        return process.output() if process else self.document.solver_log

    def stop_downloads(self) -> None:
        for stop in self.download_stops.values():
            stop.set()

    def stop_runs(self) -> None:
        # Nothing that waits may start any more.
        self.is_stopping = True
        for document in self.documents:
            document.stop_run()

    def _follow_run(self, document: Document, run: Run, process: RunProcess) -> None:
        def is_running() -> bool:
            """False once the run was cancelled, or its network was closed."""
            return document.run is run and run.status == "running"

        problem = None
        try:
            try:
                for event in process.events():
                    result = None
                    if event.file is not None and is_running():
                        try:
                            result = parts.load(process.folder / event.file)
                        except Exception as error:
                            why = f"Cannot read the results: {error}"
                            event = Event(event.step, "failed", why)
                    with self.lock:
                        if not is_running():
                            return
                        self._apply(event, result, document, run)
                    self.publish()
            except Exception as error:
                process.kill()
                problem = f"{type(error).__name__}: {error}"
            with self.lock:
                if not is_running():
                    return
                document.solver_log = process.output()
                document.process = None
                is_shown = document is self.document
                with self.at(document.id):
                    self._end_run(run, problem or process.last_output(), is_shown)
                self._start_next()
            self.publish()
        finally:
            process.clean_up()

    def _apply(
        self,
        event: Event,
        result: pypsa.Network | None,
        document: Document,
        run: Run,
    ) -> None:
        step = run.steps[event.step]
        step.status, step.message = event.status, event.message
        if result is None:
            return
        batch = self._batch_of(document, run)
        if batch is None:
            # The new results are those to look at, unless another network is shown.
            if document is self.document:
                self._show_no_runs()
        else:
            one = batch.runs[event.step]
            one.solved, one.solved_at = result, now()
            if one.name != batch.now:
                document.results_id = next(self._results_ids)
                self.carry_shapes(document)
                return
        # The same inputs and costs are the same results.
        if document.solved is None or not (
            document.results_state_id == run.state_id
            and same(document.solved.objective, result.objective)
        ):
            if document.solved is not None and not document.step_results:
                document.previous = PreviousRun(
                    document.solved, document.run_key, document.solved_at
                )
            document.run_key = uuid4().hex[:12]
        if batch is not None:
            batch.run_key = document.run_key
        document.solved_at = now()
        document.step_results[step.name] = document.solved = result
        document.forget_results()
        document.results_state_id = run.state_id
        document.results_id = next(self._results_ids)
        document.carried_state_id = None
        # Shapes can have come while it ran.
        self.carry_shapes(document)

    def _end_batch(
        self, run: Run, batch: Batch, last_output: str, is_shown: bool
    ) -> None:
        unfinished = [s for s in run.steps if s.status in {"waiting", "running"}]
        if unfinished:
            unfinished[0].status = "failed"
            unfinished[0].message = f"The solver process failed: {last_output}"
        said = self._finish_batch(self.document, batch, is_shown)
        run.message = f"{batch.label}: {said}"
        run.status, run.finished = "solved" if batch.solved else "failed", now()
        if run.status == "failed":
            failed = [step for step in run.steps if step.status == "failed"]
            run.message += f" {failed[0].message}"
        self.actor = run.actor
        outcome: Outcome = "done" if batch.solved else "failed"
        self.record(batch.action, outcome, run.message)

    def _end_run(self, run: Run, last_output: str, is_shown: bool) -> None:
        """The document is that of the run, also if another network is shown."""
        if (batch := self._batch_of(self.document, run)) is not None:
            return self._end_batch(run, batch, last_output, is_shown)
        unfinished = [step for step in run.steps if step.status != "solved"]
        if not unfinished:
            run.status, run.message = "solved", run.steps[-1].message
        else:
            step = unfinished[0]
            if step.status != "failed":
                step.status = "failed"
                step.message = f"The solver process failed: {last_output}"
            run.status, run.message = "failed", step.message
        run.finished = now()
        self.actor = run.actor
        self.record("optimize", "done" if not unfinished else "failed", run.message)

    def summary(self, log_limit: int) -> SessionState:
        n = self.network
        results = self.results
        known, pathways = self.names(), self.pathways()
        networks = {d.id: d.network for d in self.documents}
        found = {d.id: self.shown_solved(d) for d in self.documents}
        solved = {id_: each for id_, each in found.items() if each is not None}
        whole, run = solved.get(self.document.id), self.shown_run(self.document)
        scenario, period = self.shown_in(n)
        to_save = self.document.batch_to_save
        others = {
            c.name: len(c.names)
            for c in n.components
            if len(c.static)
            and c.name not in CATALOGUE
            and c.name not in {"LineType", "TransformerType", "SubNetwork"}
        }
        return {
            "state_id": self.state_id,
            "network": {
                "id": self.document.id,
                "name": self.document.name,
                "path": self.path,
                "unsaved_changes": self.dirty,
                "saving": self.document.saving is not None,
                "saves_runs": self.document.saves_runs,
                "runs_to_save": len(to_save.solved) if to_save else 0,
                "unread_runs": self.document.unread_runs,
                "counts": {t: len(grid.names(n, t)) for t in CATALOGUE},
                "other_components": others,
                "snapshots": snapshots(self.network),
            },
            "networks": [
                {
                    "id": d.id,
                    "name": known[d.id],
                    "path": d.path,
                    "state_id": d.state_id,
                    "results_id": d.results_id,
                    "unsaved_changes": d.dirty,
                    "status": d.status,
                    "has_proposal": d.proposal is not None,
                    "currency": d.notes.get("currency"),
                    "scenarios": [each["name"] for each in parts.scenarios(d.network)],
                    "periods": [each["year"] for each in parts.periods(d.network)],
                    "year": pathways[d.id].year,
                    "pathway": pathways[d.id].name,
                }
                for d in self.documents
            ],
            "workspace": str(self.workspace),
            "downloads": self.downloads,
            "save_problem": self.save_problem,
            "parts": {
                "scenarios": parts.scenarios(n),
                "periods": parts.periods(n),
                "scenario": scenario,
                "period": period,
                "cases": shown_cases(self.compared_in(networks)),
            },
            **self.chosen,
            "charted": self.charted,
            "optimization": self.run,
            "sensitivity": self.document.sweep_info(),
            "workflow": self.document.workflow_info(),
            "results": None
            if whole is None or results is None
            else {
                "id": self.results_id,
                "objective": grid.to_json(whole.objective),
                "outdated": self.document.is_outdated(run),
                "snapshots": snapshots(results),
                "scenarios": [s["name"] for s in parts.scenarios(whole)],
                "periods": [p["year"] for p in parts.periods(whole)],
                "run": run,
                "scenario": self.shown_in(whole)[0],
                "period": self.shown_in(whole)[1],
                "cases": shown_cases(self.compared_in(solved)),
            },
            "waiting_for_confirmation": list(self.pending.values()),
            "chat_model": self.model.state(),
            "chat_context": self.chat_context,
            "preview": self.preview,
            "proposal": self.proposal.info() if self.proposal else None,
            "notes_id": self.notes_id,
            "currency": self.notes.get("currency"),
            "view_requests": list(self.view_requests),
            "view": self.view,
            "next_undo": self.undo_steps[-1].summary if self.undo_steps else None,
            "next_redo": self.redo_steps[-1].summary if self.redo_steps else None,
            "log": list(self.log)[-log_limit:] if log_limit else [],
        }
