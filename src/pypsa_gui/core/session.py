"""The one shared state: network, selection, undo steps, runs and log."""

import math
import os
import threading
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from typing import Any, Literal, TypedDict, cast
from uuid import uuid4

import pypsa

from pypsa_gui.core import grid, groups, parts
from pypsa_gui.core import selection as selecting
from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.example import build_example
from pypsa_gui.core.grid import ActionError, Amount, Json
from pypsa_gui.core.groups import Member
from pypsa_gui.core.parts import Cases, Parts, ShownCases
from pypsa_gui.core.proposal import Decision, Proposal, ProposalInfo
from pypsa_gui.core.runs import Actor, Event, Run, RunProcess, Step, StepPlan
from pypsa_gui.core.selection import Selected, SelectedGroup, Selection

UNDO_STEPS = 50
REQUESTS = 10
NOTES = "pypsa_gui"
"""Where a network file has the notes, in the meta data of the network."""
RUN = "run"
"""Among the notes in a file: the run that its results are from."""
LOG_ENTRIES = 1000
KEPT_CASES = 24
"""So many pairs of a scenario and a period stay ready, or all of the last results."""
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


@dataclass
class Pending:
    id: str
    time: str
    actor: Actor
    action: str
    arguments: Json
    reason: str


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
    counts: dict[ComponentType, int]
    other_components: dict[str, int]
    snapshots: Snapshots


class ResultsInfo(TypedDict):
    id: int
    """Changes with each run, each opened network and each shown part, but not when
    a network is edited."""
    objective: Amount
    outdated: bool
    snapshots: Snapshots
    scenarios: list[str]
    periods: list[int]
    scenario: str | None
    """The one that all results show, like the period."""
    period: int | None
    cases: ShownCases
    """What the statistics of the results compare."""


class ViewRequest(TypedDict):
    """What the agent wants the views of the human to show."""

    id: int
    """Rises with each request."""
    action: str
    """The action that asked for it. The views get all of its arguments."""
    arguments: dict[str, Any]


class SessionState(TypedDict):
    state_id: int
    network: NetworkInfo
    workspace: str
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
    results: ResultsInfo | None
    waiting_for_confirmation: list[Pending]
    preview: bool
    """The changes of the agent wait as a proposal until the human applies them."""
    proposal: ProposalInfo | None
    notes_id: int
    """Changes with what features keep beside the network, such as the report."""
    view_requests: list[ViewRequest]
    """The last ones. A page follows those that are newer than itself."""
    view: dict[str, Any]
    """What the human sees now, in the words of the actions that show it. Empty if the
    GUI is closed."""
    next_undo: str | None
    next_redo: str | None
    log: list[LogEntry]


@dataclass
class UndoStep:
    summary: str
    state_id: int
    network: pypsa.Network
    needs_confirmation: bool = False
    """An agent may not repeat it without the human either."""
    renames: list[selecting.Rename] = field(default_factory=list)
    """What gets another name on the way to this network."""


@dataclass
class Before:
    """What a rename changes beside the network, to go back if the action fails."""

    chosen: Selection
    charted: Selection | None
    notes: Json
    note_steps: dict[str, deque[Any]]
    notes_id: int


Shown = tuple[str | None, int | None]
"""A scenario and an investment period."""


def same(one: float | None, other: float | None) -> bool:
    return one is not None and other is not None and math.isclose(one, other)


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
    count = math.prod(max(1, number) for number in parts.count(cases).values())
    if count > MOST_CASES:
        raise ActionError(f"Compare at most {MOST_CASES} cases at once, not {count}.")


def snapshots(n: pypsa.Network) -> Snapshots:
    return {
        "count": len(n.snapshots),
        "first": grid.snapshot_label(n.snapshots[0]),
        "last": grid.snapshot_label(n.snapshots[-1]),
    }


@dataclass
class Session:
    workspace: Path
    network: pypsa.Network = field(default_factory=build_example)
    actor: Actor = "human"
    path: str | None = None
    chosen: Selection = field(default_factory=selecting.nothing)
    charted: Selection | None = None
    renames: list[selecting.Rename] = field(default_factory=list)
    """Those of the action that runs now."""
    undo_steps: deque[UndoStep] = field(
        default_factory=lambda: deque(maxlen=UNDO_STEPS)
    )
    redo_steps: list[UndoStep] = field(default_factory=list)
    log: deque[LogEntry] = field(default_factory=lambda: deque(maxlen=LOG_ENTRIES))
    pending: dict[str, Pending] = field(default_factory=dict)
    preview: bool = False
    proposal: Proposal | None = None
    decision: Decision | None = None
    """The last one about a proposal."""
    view_requests: deque[ViewRequest] = field(
        default_factory=lambda: deque(maxlen=REQUESTS)
    )
    view: dict[str, Any] = field(default_factory=dict)
    run: Run | None = None
    solved: pypsa.Network | None = None
    """The results of all scenarios and periods."""
    results_state_id: int | None = None
    results_id: int = 0
    run_key: str | None = None
    """Tells the run of the results from others, also in another session."""
    step_results: dict[str, pypsa.Network] = field(default_factory=dict)
    scenario: str | None = None
    """What the human or the agent has chosen last. It may not exist any more."""
    period: int | None = None
    cases: Cases = field(default_factory=Cases)
    """What the statistics compare. Empty lists stand for what is shown."""
    network_id: int = 0
    state_id: int = 0
    saved_state_id: int = 0
    notes: Json = field(default_factory=dict)
    """What features keep beside the network, by name. Its file has it, too. It is no
    input, so that a change of it does not make the results outdated."""
    note_steps: dict[str, deque[Any]] = field(default_factory=dict)
    """What each note was before."""
    notes_id: int = 0
    saved_notes_id: int = 0
    lock: threading.RLock = field(default_factory=threading.RLock)
    listeners: list[Callable[[], None]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.workspace = self.workspace.resolve()
        self._state_ids = count(1)
        self._log_ids = count(1)
        self._run_ids = count(1)
        self._request_ids = count(1)
        self._proposal_ids = count(1)
        self._process: RunProcess | None = None
        self._solver_log = ""
        self._members: tuple[pypsa.Network, int, dict[str, groups.Members]] | None = (
            None
        )
        self._inputs: dict[Shown, pypsa.Network] = {}
        self._inputs_of: tuple[pypsa.Network, int] | None = None
        self._results: list[tuple[pypsa.Network, Shown, pypsa.Network]] = []

    @property
    def inputs(self) -> pypsa.Network:
        """The network in the shown scenario, only to read."""
        return self.inputs_of(self.shown_in(self.network)[0], None)

    @property
    def period_inputs(self) -> pypsa.Network:
        """The inputs in the shown investment period, only to read."""
        return self.inputs_of(*self.shown_in(self.network))

    def inputs_of(self, scenario: str | None, period: int | None) -> pypsa.Network:
        """The inputs in one scenario and period, only to read. None leaves all."""
        n = self.network
        if self._inputs_of is None or (
            self._inputs_of[0] is not n or self._inputs_of[1] != self.state_id
        ):
            self._inputs, self._inputs_of = {}, (n, self.state_id)
        key = (scenario, period)
        if key == (None, None):
            return n
        if key not in self._inputs:
            self._inputs[key] = (
                parts.one_scenario(n, scenario)
                if period is None
                else parts.one_period(self.inputs_of(scenario, None), period)
            )
        return self._inputs[key]

    def members(self, group: str) -> groups.Members:
        """The components of each label in the shown scenario, only to read."""
        n, known = self.inputs, self._members
        if known is None or known[0] is not n or known[1] != self.state_id:
            known = self._members = (n, self.state_id, {})
        if group not in known[2]:
            known[2][group] = groups.members(n, group)
        return known[2][group]

    @property
    def results(self) -> pypsa.Network | None:
        """The results of the shown scenario and period."""
        return None if self.solved is None else self.shown_results(self.solved)

    def shown_results(self, n: pypsa.Network) -> pypsa.Network:
        return self.results_of(n, *self.shown_in(n))

    def results_of(
        self, n: pypsa.Network, scenario: str | None, period: int | None
    ) -> pypsa.Network:
        """The results of a solved network in one scenario and period."""
        wanted = (scenario, period)
        if wanted == (None, None):
            return n
        for i, (solved, part, _) in enumerate(self._results):
            if solved is n and part == wanted:
                # The one that was not used for longest goes first.
                self._results.append(self._results.pop(i))
                return self._results[-1][2]
        found = (
            parts.scenario_results(n, scenario)
            if period is None
            else parts.period_results(self.results_of(n, scenario, None), period)
        )
        # An expected value and a total need all of them each time.
        all_parts = (len(parts.scenarios(n)) + 1) * (len(parts.periods(n)) + 1)
        most = max(KEPT_CASES, all_parts)
        self._results = [*self._results[1 - most :], (n, wanted, found)]
        return found

    def compared_in(self, n: pypsa.Network, cases: Cases | None = None) -> Cases:
        """What to compare in a network, by default what the statistics show."""
        return parts.fit(n, cases or self.cases, *self.shown_in(n))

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
        return (self.state_id, self.notes_id) != (
            self.saved_state_id,
            self.saved_notes_id,
        )

    @property
    def results_outdated(self) -> bool:
        return self.results_state_id != self.state_id

    def record(self, action: str, outcome: Outcome, summary: str) -> None:
        entry = LogEntry(
            next(self._log_ids), now(), self.actor, action, outcome, summary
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

    def note(self, name: str, value: Any) -> None:
        """Keep something beside the network. It has to fit into JSON."""
        steps = self.note_steps.setdefault(name, deque(maxlen=UNDO_STEPS))
        steps.append(self.notes.get(name))
        self.notes = {**self.notes, name: value}
        self.notes_id += 1

    def undo_note(self, name: str) -> None:
        """Take back the last change of a note. Undo of the network leaves it alone."""
        steps = self.note_steps.get(name)
        if not steps:
            raise ActionError(f"There is nothing to undo in the {name}.")
        self.notes = {**self.notes, name: steps.pop()}
        self.notes_id += 1

    def save(self, file: Path) -> None:
        """Write the network with its notes, and its results if they are up to date."""
        current = self.solved if not self.results_outdated else None
        n = self.network if current is None else current
        partial = file.with_name(f".{file.stem}.partial.nc")
        meta = n.meta
        try:
            if self.notes:
                run = {} if current is None else {RUN: self.run_key}
                n.meta = {**meta, NOTES: self.notes | run}
            n.export_to_netcdf(partial)
            os.replace(partial, file)
        finally:
            n.meta = meta
            partial.unlink(missing_ok=True)
        self.path = str(file.relative_to(self.workspace))
        self.saved_state_id, self.saved_notes_id = self.state_id, self.notes_id

    def mark_changed(self) -> None:
        self.state_id = next(self._state_ids)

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
        return Before(
            deepcopy(self.chosen),
            deepcopy(self.charted),
            self.notes,
            self.note_steps,
            self.notes_id,
        )

    def go_back(self, to: Before) -> None:
        self.chosen, self.charted = to.chosen, to.charted
        self.notes, self.note_steps = to.notes, to.note_steps
        self.notes_id = to.notes_id

    def follow_renames(self, renames: list[selecting.Rename]) -> None:
        """Keep selected what an action has renamed, and mentioned in the notes."""
        self.renames = [*self.renames, *renames]
        for change in renames:
            for chosen in (self.chosen, self.charted):
                if chosen is not None:
                    selecting.rename(chosen, change)
            renamed = selecting.rename_in(self.notes, change)
            if renamed != self.notes:
                self.notes = renamed
                self.notes_id += 1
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
            proposal.id, applied, proposal.then, proposal.dropped, self.actor
        )
        self.proposal = None
        self.forget_apply()
        return proposal

    def forget_apply(self) -> None:
        """Drop the question to apply a proposal, because that has changed or ended."""
        self.pending = {
            id_: pending
            for id_, pending in self.pending.items()
            if pending.action != "apply_proposal"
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

    def replace_network(self, network: pypsa.Network, path: str | None) -> None:
        notes = network.meta.get(NOTES)
        self.notes = dict(notes) if isinstance(notes, dict) else {}
        run = self.notes.pop(RUN, None)
        self.run_key = run if isinstance(run, str) else uuid4().hex[:12]
        self.note_steps = {}
        self.notes_id += 1
        self.saved_notes_id = self.notes_id
        network.meta = {k: v for k, v in network.meta.items() if k != NOTES}
        self.solved = network if network.is_solved else None
        self._results = []
        self.network = parts.copy_network(network) if network.is_solved else network
        if self.solved is not None:
            grid.drop_results(self.network)
        self.network_id += 1
        self.results_id += 1
        self.mark_changed()
        self.saved_state_id = self.state_id
        self.results_state_id = self.state_id if self.solved is not None else None
        self.path = path
        self.chosen, self.charted = selecting.nothing(), None
        self.cases = Cases()
        if self.proposal is not None:
            self.decide(False)
        self.undo_steps.clear()
        self.redo_steps.clear()
        self.stop_run()
        self.run = None
        self.step_results = {}
        self._solver_log = ""

    def file(self, path: str, suffix: str = ".nc") -> Path:
        target = (self.workspace / path).resolve()
        if not target.is_relative_to(self.workspace):
            raise ActionError("The file must be inside the workspace folder.")
        if target.suffix != suffix:
            raise ActionError(f"The file name must end in '{suffix}'.")
        return target

    def start_run(self, plan: list[StepPlan]) -> Run:
        if self.run is not None and self.run.status == "running":
            raise ActionError("An optimization is running already.")
        self._process = RunProcess(self.network, plan)
        steps = [Step(planned.name) for planned in plan]
        self.run = Run(next(self._run_ids), self.actor, self.state_id, now(), steps)
        self.step_results = {}
        threading.Thread(
            target=self._follow_run, args=(self.run, self._process), daemon=True
        ).start()
        return self.run

    def cancel_run(self) -> None:
        if self.run is None or self.run.status != "running":
            raise ActionError("No optimization is running.")
        for step in self.run.steps:
            if step.status == "running":
                step.status, step.message = "cancelled", "Cancelled."
        self.run.status, self.run.message = "cancelled", "Optimization cancelled."
        self.run.finished = now()
        self.stop_run()

    def solver_log(self) -> str:
        """What the solver has printed in the last run, also while it runs."""
        return self._process.output() if self._process else self._solver_log

    def stop_run(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._solver_log = self._process.output()
            self._process = None

    def _follow_run(self, run: Run, process: RunProcess) -> None:
        problem = None
        try:
            try:
                for event in process.events():
                    with self.lock:
                        if not self._is_running(run):
                            return
                        self._apply(event, run, process.folder)
                    self.publish()
            except Exception as error:
                process.kill()
                problem = f"{type(error).__name__}: {error}"
            with self.lock:
                if not self._is_running(run):
                    return
                self._solver_log = process.output()
                self._process = None
                self._end_run(run, problem or process.last_output())
            self.publish()
        finally:
            process.clean_up()

    def _is_running(self, run: Run) -> bool:
        """False once the run was cancelled, or another network was opened."""
        return self.run is run and run.status == "running"

    def _apply(self, event: Event, run: Run, folder: Path) -> None:
        step = run.steps[event.step]
        step.status, step.message = event.status, event.message
        if event.file is None:
            return
        try:
            result = parts.load(folder / event.file)
        except Exception as error:
            step.status, step.message = "failed", f"Cannot read the results: {error}"
            return
        # The same inputs and costs are the same results.
        if self.solved is None or not (
            self.results_state_id == run.state_id
            and same(self.solved.objective, result.objective)
        ):
            self.run_key = uuid4().hex[:12]
        self.step_results[step.name] = self.solved = result
        self._results = []
        self.results_state_id = run.state_id
        self.results_id += 1

    def _end_run(self, run: Run, last_output: str) -> None:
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
        scenario, period = self.shown_in(n)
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
                "id": self.network_id,
                "name": n.name,
                "path": self.path,
                "unsaved_changes": self.dirty,
                "counts": {t: len(grid.names(n, t)) for t in CATALOGUE},
                "other_components": others,
                "snapshots": snapshots(self.network),
            },
            "workspace": str(self.workspace),
            "parts": {
                "scenarios": parts.scenarios(n),
                "periods": parts.periods(n),
                "scenario": scenario,
                "period": period,
                "cases": shown_cases(self.compared_in(n)),
            },
            **self.chosen,
            "charted": self.charted,
            "optimization": self.run,
            "results": None
            if self.solved is None or results is None
            else {
                "id": self.results_id,
                "objective": grid.to_json(self.solved.objective),
                "outdated": self.results_outdated,
                "snapshots": snapshots(results),
                "scenarios": [s["name"] for s in parts.scenarios(self.solved)],
                "periods": [p["year"] for p in parts.periods(self.solved)],
                "scenario": self.shown_in(self.solved)[0],
                "period": self.shown_in(self.solved)[1],
                "cases": shown_cases(self.compared_in(self.solved)),
            },
            "waiting_for_confirmation": list(self.pending.values()),
            "preview": self.preview,
            "proposal": self.proposal.info() if self.proposal else None,
            "notes_id": self.notes_id,
            "view_requests": list(self.view_requests),
            "view": self.view,
            "next_undo": self.undo_steps[-1].summary if self.undo_steps else None,
            "next_redo": self.redo_steps[-1].summary if self.redo_steps else None,
            "log": list(self.log)[-log_limit:] if log_limit else [],
        }
