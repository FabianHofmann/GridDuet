"""One open network, with all that belongs to it and to no other."""

import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Literal

import pypsa

from gridduet.core import groups, parts, settings, shapes
from gridduet.core import selection as selecting
from gridduet.core.grid import Json
from gridduet.core.proposal import Proposal
from gridduet.core.runs import Run, RunProcess, StepPlan
from gridduet.core.sweep import Sweep, SweepInfo

UNDO_STEPS = 50
KEPT_CASES = 24
"""So many pairs of a scenario and a period stay ready, or all of the last results."""

Shown = tuple[str | None, int | None]
"""A scenario and an investment period."""
Status = Literal["queued", "running", "solved", "outdated", "unsolved"]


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
class Saving:
    """A file that is being written, while others go on using the network."""

    network: int
    version: tuple[int, int, str]
    run: str | None
    done: threading.Event = field(default_factory=threading.Event)
    problem: str | None = None


@dataclass
class PreviousRun:
    """The results that a run has replaced, to compare the new ones with them."""

    solved: pypsa.Network
    run_key: str | None
    solved_at: str | None


@dataclass
class Document:
    """The ids come from the session, so that no two networks have the same."""

    id: int
    network: pypsa.Network
    state_id: int
    name: str = ""
    """Not in the undo steps, and no input that makes results outdated."""
    path: str | None = None
    is_start: bool = False
    """The example with which the application starts. It makes room for another one."""
    undo_steps: deque[UndoStep] = field(
        default_factory=lambda: deque(maxlen=UNDO_STEPS)
    )
    redo_steps: list[UndoStep] = field(default_factory=list)
    proposal: Proposal | None = None
    run: Run | None = None
    process: RunProcess | None = None
    solver_log: str = ""
    solved: pypsa.Network | None = None
    """The results of all scenarios and periods."""
    results_state_id: int | None = None
    results_id: int = 0
    run_key: str | None = None
    """Tells the run of the results from others, also in another session."""
    solved_at: str | None = None
    """When the results came, in this session."""
    previous: PreviousRun | None = None
    plan: list[StepPlan] = field(default_factory=list)
    """Of its last run."""
    baselines: list[int] = field(default_factory=list)
    """Networks that this one is compared with, the most important one first: runs of it
    that were kept, and the network that it is a copy of."""
    step_results: dict[str, pypsa.Network] = field(default_factory=dict)
    sweep: Sweep | None = None
    """The last sensitivity. The file does not have its results."""
    same_inputs: dict[int, int] = field(default_factory=dict)
    """Of states that differ from an earlier one only in what is not optimized, such as
    shapes: that earlier one."""
    carried_state_id: int | None = None
    """The state whose shapes and labels the results have."""
    notes: Json = field(default_factory=dict)
    """What features keep beside the network, by name. Its file has it, too. It is no
    input, so that a change of it does not make the results outdated."""
    note_steps: dict[str, deque[Any]] = field(default_factory=dict)
    """What each note was before."""
    notes_id: int = 0
    saved: tuple[int, int, str] | None = None
    """What the file has, see `version`. None if it was never in a file."""
    saved_run: str | None = None
    """The run whose results are in the file, see `run_key`."""
    saving: Saving | None = None
    written_path: str | None = None
    """The last file that was complete. `path` can be one that is still being saved."""

    def __post_init__(self) -> None:
        self.written_path = self.path
        self._members: tuple[pypsa.Network, int, dict[str, groups.Members]] | None = (
            None
        )
        self._inputs: dict[Shown, pypsa.Network] = {}
        self._inputs_of: tuple[pypsa.Network, int] | None = None
        self._results: list[tuple[pypsa.Network, Shown, pypsa.Network]] = []

    @property
    def version(self) -> tuple[int, int, str]:
        return self.state_id, self.notes_id, self.name

    @property
    def dirty(self) -> bool:
        # An undo can lead back to what the file had before the save that still runs.
        return self.saving is not None or self.version != self.saved

    @property
    def results_outdated(self) -> bool:
        return self._optimized(self.results_state_id) != self._optimized(self.state_id)

    @property
    def sweep_outdated(self) -> bool:
        if self.sweep is None or (self.is_queued and self.run_is_sweep):
            # It starts with the inputs of then.
            return False
        return self._optimized(self.sweep.state_id) != self._optimized(self.state_id)

    @property
    def run_is_sweep(self) -> bool:
        """Whether its last run is the one of the sensitivity."""
        return bool(self.run and self.sweep and self.run.sweep == self.sweep.id)

    @property
    def is_apart(self) -> bool:
        """Whether its own results are those of no run of the sensitivity."""
        run_key = None if self.sweep is None else self.sweep.run_key
        return self.solved is not None and (run_key is None or run_key != self.run_key)

    @property
    def own_run(self) -> str | None:
        """The run of the sensitivity with the results of the network itself."""
        return None if self.sweep is None or self.is_apart else self.sweep.now

    @property
    def runs(self) -> dict[str, pypsa.Network]:
        """The results of the last sensitivity, by the name of the run."""
        return {} if self.sweep is None else self.sweep.solved

    def results_in(self, run: str | None) -> pypsa.Network | None:
        """Those of a run of the sensitivity, or its own."""
        return self.solved if run is None else self.runs.get(run)

    def is_outdated(self, run: str | None) -> bool:
        return self.results_outdated if run is None else self.sweep_outdated

    def sweep_info(self) -> SweepInfo | None:
        sweep = self.sweep
        if sweep is None:
            return None
        if self.is_queued and self.run_is_sweep:
            sweep.follow(self.network)
        return {
            "id": sweep.id,
            "title": sweep.title,
            "unit": sweep.unit,
            "type": sweep.setup.type,
            "attribute": sweep.setup.attribute,
            "change": sweep.setup.change,
            "names": sweep.setup.names,
            "scenario": sweep.setup.scenario,
            "runs": [
                {
                    "name": run.name,
                    "value": run.value,
                    "status": run.step.status,
                    "message": run.step.message,
                }
                for run in sweep.runs
            ],
            "now": sweep.now,
            "is_apart": self.is_apart,
            "outdated": self.sweep_outdated,
        }

    def _optimized(self, state_id: int | None) -> int | None:
        return None if state_id is None else self.same_inputs.get(state_id, state_id)

    def note_same_inputs(self, state_id: int, earlier: int) -> None:
        """This state has the same results as an earlier one."""
        self.same_inputs[state_id] = self.same_inputs.get(earlier, earlier)

    def carry_shapes(self) -> bool:
        """Give the results the shapes and labels of the network, if they are current.

        They are saved with it, and the statistics can group by the labels. Returns
        whether a label has changed.
        """
        is_changed = self._carry_to_runs()
        known = self.carried_state_id or self.results_state_id
        if self.solved is None or self.results_outdated or known == self.state_id:
            return is_changed
        old, new = self.solved, parts.copy_network(self.solved)
        is_changed |= shapes.carry(self.network, new)
        self.solved = new
        self.step_results = {
            name: new if n is old else n for name, n in self.step_results.items()
        }
        self.forget_results()
        self.carried_state_id = self.state_id
        return is_changed

    def _carry_to_runs(self) -> bool:
        is_changed = False
        for run in self.sweep.runs if self.sweep and not self.sweep_outdated else []:
            if run.solved is None or run.carried_state_id == self.state_id:
                continue
            run.solved = parts.copy_network(run.solved)
            is_changed |= shapes.carry(self.network, run.solved)
            run.carried_state_id = self.state_id
            self.forget_results()
        return is_changed

    @property
    def is_running(self) -> bool:
        return self.run is not None and self.run.status == "running"

    @property
    def is_queued(self) -> bool:
        """Its run starts when that of another network has ended."""
        return self.run is not None and self.run.status == "queued"

    @property
    def status(self) -> Status:
        if self.is_running:
            return "running"
        if self.is_queued:
            return "queued"
        if self.solved is None:
            return "unsolved"
        return "outdated" if self.results_outdated else "solved"

    @property
    def is_untouched(self) -> bool:
        return self.is_start and not (
            self.path
            or self.dirty
            or self.undo_steps
            or self.redo_steps
            or self.run
            or self.proposal
        )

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

    def members(self, group: str, scenario: str | None) -> groups.Members:
        """The components of each label in a scenario, only to read."""
        n, known = self.inputs_of(scenario, None), self._members
        if known is None or known[0] is not n or known[1] != self.state_id:
            known = self._members = (n, self.state_id, {})
        if group not in known[2]:
            known[2][group] = groups.members(n, group)
        return known[2][group]

    def results_of(
        self, n: pypsa.Network, scenario: str | None, period: int | None
    ) -> pypsa.Network:
        """The results of a solved network in one scenario and period.

        Without the snapshots that were not optimized.
        """
        wanted = (scenario, period)
        if wanted == (None, None) and settings.solved_window(n) is None:
            return n
        for i, (solved, part, _) in enumerate(self._results):
            if solved is n and part == wanted:
                # The one that was not used for longest goes first.
                self._results.append(self._results.pop(i))
                return self._results[-1][2]
        if period is not None:
            found = parts.period_results(self.results_of(n, scenario, None), period)
        elif scenario is not None:
            found = parts.scenario_results(self.results_of(n, None, None), scenario)
        else:
            found = settings.optimized(n)
        # An expected value and a total need all of them each time.
        all_parts = (len(parts.scenarios(n)) + 1) * (len(parts.periods(n)) + 1)
        most = max(KEPT_CASES, all_parts * max(1, len(self.runs)))
        self._results = [*self._results[1 - most :], (n, wanted, found)]
        return found

    def forget_results(self) -> None:
        """Free the memory of the parts of older results."""
        self._results = []

    def stop_run(self) -> None:
        if self.process is not None:
            self.process.kill()
            self.solver_log = self.process.output()
            self.process = None
