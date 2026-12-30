"""A recipe of stages: plain data that is kept beside the network, not in it."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields
from typing import Any

import pandas as pd
import pypsa
import yaml

from pypsa_workflows.handover import Handover, apply_handover, solved_snapshots
from pypsa_workflows.inputs import (
    Patch,
    apply_inputs,
    apply_scale,
    check_inputs,
    check_scale,
)
from pypsa_workflows.run import RUNNERS, Runner, StageFailed, StageResult

Kept = Mapping[tuple[str, str], tuple[pd.Series, pd.DataFrame | None]]
"""Inputs as they were before a handover: the constants and the series."""


def restore(n: pypsa.Network, kept: Kept) -> None:
    """Take a handover back, so that a later stage can choose again."""
    for (component, attribute), (constants, series) in kept.items():
        c = n.components[component]
        c.static[attribute] = constants
        if series is not None:
            c.dynamic[attribute] = series


@dataclass(frozen=True)
class Stage:
    """One stage of a workflow.

    It builds on another stage: it starts with the inputs of that one, applies its own
    changes, and then receives results. Its changes hold for the stages that build on
    it, too. What it has received holds only for itself.

    Attributes
    ----------
    name
        Unique in the workflow.
    run
        What to do, by default ``"optimize"``. ``"power_flow"`` is the other kind.
    after
        The stage to build on, by default the one before. Another one starts a branch.
    inputs
        Values to set: component, attribute and value.
    scale
        Factors for inputs, in the same form.
    handover
        Which results of the stage before become inputs.
    overrides
        Changes to the model for this stage only, as in ``n.optimize(overrides=…)``.
    options
        Further arguments of the run, such as ``snapshots``.
    """

    name: str
    run: str = "optimize"
    after: str | None = None
    inputs: Patch = field(default_factory=dict)
    scale: Patch = field(default_factory=dict)
    handover: Handover = field(default_factory=Handover)
    overrides: Sequence[Any] = ()
    options: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Stage:
        """Read a stage from plain data."""
        known = {f.name for f in fields(cls)}
        if unknown := sorted(set(data) - known):
            msg = f"A stage has no {', '.join(map(repr, unknown))}."
            raise ValueError(msg)
        if not isinstance(data.get("name"), str) or not data["name"].strip():
            msg = "A stage needs a name."
            raise ValueError(msg)
        for name in ("inputs", "scale", "handover", "options"):
            if not isinstance(data.get(name) or {}, Mapping):
                msg = f"'{name}' of stage '{data['name']}' must be a mapping."
                raise ValueError(msg)
        for name in ("inputs", "scale"):
            for component, entries in (data.get(name) or {}).items():
                if not isinstance(entries, Mapping):
                    msg = f"'{name}' of {component} must map attributes to values."
                    raise ValueError(msg)
        overrides = data.get("overrides") or []
        is_list = isinstance(overrides, Sequence) and not isinstance(overrides, str)
        if not is_list or not all(isinstance(one, Mapping) for one in overrides):
            # A text would be the path of a file, which a recipe has no business with.
            msg = f"'overrides' of stage '{data['name']}' must be a list of mappings."
            raise ValueError(msg)
        for name in ("run", "after"):
            if not isinstance(data.get(name) or "", str):
                msg = f"'{name}' of stage '{data['name']}' must be a text."
                raise ValueError(msg)
        given = {name: value for name, value in data.items() if value is not None}
        handover = Handover.from_dict(given.pop("handover", {}))
        return cls(**given, handover=handover)

    def to_dict(self) -> dict[str, Any]:
        """Return the stage as plain data, without what is left at its default."""
        found: dict[str, Any] = {"name": self.name}
        if self.run != "optimize":
            found["run"] = self.run
        if self.after is not None:
            found["after"] = self.after
        for name in ("inputs", "scale"):
            if patch := getattr(self, name):
                found[name] = {c: dict(entries) for c, entries in patch.items()}
        if self.handover:
            found["handover"] = self.handover.to_dict()
        if self.overrides:
            found["overrides"] = list(self.overrides)
        if self.options:
            found["options"] = dict(self.options)
        return found

    def check(self, n: pypsa.Network) -> None:
        """Find what does not fit the network, before anything runs."""
        written = check_inputs(n, self.inputs) | check_scale(n, self.scale)
        received = {(c, attribute) for c, _, attribute in self.handover.destinations(n)}
        if both := sorted(written & received):
            component, attribute = both[0]
            msg = (
                f"Stage '{self.name}' both changes '{attribute}' of {component} and "
                "receives it from the stage before."
            )
            raise ValueError(msg)

    def prepare(self, n: pypsa.Network, solved: pd.Index | None = None) -> Kept:
        """Apply the changes, and then the handover, to the solved parent in place.

        Returns what the handover has written over, for `restore`.
        """
        self.check(n)
        solved = solved_snapshots(n) if solved is None else solved
        apply_inputs(n, self.inputs)
        apply_scale(n, self.scale)
        kept = {
            (c, attribute): (
                n.components[c].static[attribute].copy(),
                n.components[c].dynamic[attribute].copy()
                if attribute in n.components[c].dynamic
                else None,
            )
            for c, _, attribute in self.handover.destinations(n)
        }
        if self.handover:
            apply_handover(n, self.handover, snapshots=solved)
        return kept


@dataclass(frozen=True, init=False)
class Workflow:
    """Stages on one network layout, in the order in which they run.

    Examples
    --------
    >>> workflow = Workflow.from_yaml('''
    ... stages:
    ...   - name: expansion
    ...   - name: dispatch
    ...     handover: {p_nom: set, s_nom: set, e_nom: set}
    ... ''')
    >>> [stage.name for stage in workflow.stages]
    ['expansion', 'dispatch']
    """

    stages: tuple[Stage, ...]

    def __init__(self, stages: Sequence[Stage]) -> None:
        if not stages:
            msg = "A workflow needs at least one stage."
            raise ValueError(msg)
        seen: list[str] = []
        for stage in stages:
            if stage.name in seen:
                msg = f"There are two stages '{stage.name}'."
                raise ValueError(msg)
            if stage.after is not None and stage.after not in seen:
                msg = (
                    f"Stage '{stage.name}' builds on '{stage.after}', which is no "
                    "stage before it."
                )
                raise ValueError(msg)
            if stage.handover and not seen:
                msg = f"Stage '{stage.name}' is the first one, so it receives nothing."
                raise ValueError(msg)
            seen.append(stage.name)
        object.__setattr__(self, "stages", tuple(stages))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Workflow:
        """Read a recipe from plain data."""
        stages = data.get("stages") if isinstance(data, Mapping) else None
        if not isinstance(stages, Sequence) or isinstance(stages, str):
            msg = "A workflow needs a list of 'stages'."
            raise ValueError(msg)
        if unknown := sorted(set(data) - {"stages"}):
            msg = f"A workflow has no {', '.join(map(repr, unknown))}."
            raise ValueError(msg)
        if not all(isinstance(stage, Mapping) for stage in stages):
            msg = "Each stage must be a mapping with a name."
            raise ValueError(msg)
        return cls([Stage.from_dict(stage) for stage in stages])

    @classmethod
    def from_yaml(cls, text: str) -> Workflow:
        """Read a recipe from YAML."""
        try:
            return cls.from_dict(yaml.safe_load(text))
        except yaml.YAMLError as error:
            msg = f"This is no YAML: {error}"
            raise ValueError(msg) from None

    def to_dict(self) -> dict[str, Any]:
        """Return the recipe as plain data."""
        return {"stages": [stage.to_dict() for stage in self.stages]}

    def to_yaml(self) -> str:
        """Return the recipe as YAML."""
        return yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True)

    def parent(self, index: int) -> int | None:
        """Return the position of the stage that this one builds on."""
        after = self.stages[index].after
        if after is None:
            return index - 1 if index else None
        return next(i for i, stage in enumerate(self.stages) if stage.name == after)

    def check(
        self, n: pypsa.Network, runners: Mapping[str, Runner] | None = None
    ) -> None:
        """Find what does not fit the network, before anything runs.

        Raises
        ------
        ValueError
            With the first problem.
        """
        known = {**RUNNERS, **(runners or {})}
        for stage in self.stages:
            if stage.run not in known:
                msg = f"A stage can run {', '.join(known)}, not '{stage.run}'."
                raise ValueError(msg)
            stage.check(n)

    def iterate(
        self,
        n: pypsa.Network,
        runners: Mapping[str, Runner] | None = None,
        on_start: Callable[[int, Stage], None] | None = None,
        copy: Callable[[pypsa.Network], pypsa.Network] = pypsa.Network.copy,
    ) -> Iterator[StageResult]:
        """Run the stages and yield the result of each one. `n` stays as it is.

        A stage without a solution stops those that build on it, but no other branch.

        Parameters
        ----------
        n
            The network with the inputs that all stages share.
        runners
            Functions for other kinds of stages, or instead of those of this package.
        on_start
            Called before each stage that runs.
        copy
            How to copy a network, for those who can share its series.
        """
        self.check(n, runners)
        known = {**RUNNERS, **(runners or {})}
        parents = [self.parent(i) for i in range(len(self.stages))]
        solved: dict[int | None, tuple[pypsa.Network, pd.Index]] = {
            None: (n, solved_snapshots(n))
        }
        for i, stage in enumerate(self.stages):
            parent = parents[i]
            if parent not in solved:
                assert parent is not None
                why = f"Not run, because '{self.stages[parent].name}' has no solution."
                yield StageResult(stage, "skipped", why)
                continue
            if on_start is not None:
                on_start(i, stage)
            before, snapshots = solved[parent]
            start = _copy(before, copy)
            result, found, kept = _run(stage, start, snapshots, known[stage.run])
            later = parents[i + 1 :]
            if result.network is not None and i in later:
                solved[i] = (copy(result.network), found)
                restore(solved[i][0], kept)
            # Each one has all series of the network, so keep only what is still needed.
            solved = {k: v for k, v in solved.items() if k is None or k in later}
            yield result

    def run(
        self, n: pypsa.Network, runners: Mapping[str, Runner] | None = None
    ) -> dict[str, StageResult]:
        """Run all stages and return their results by name. `n` stays as it is."""
        return {result.stage.name: result for result in self.iterate(n, runners)}


def _copy(
    n: pypsa.Network, copy: Callable[[pypsa.Network], pypsa.Network]
) -> pypsa.Network:
    """Copy a network that can still have its model, which a solver may hold."""
    model = getattr(n, "_model", None)
    if model is None:
        return copy(n)
    n._model = None
    try:
        return copy(n)
    finally:
        n._model = model


def _run(
    stage: Stage, n: pypsa.Network, snapshots: pd.Index, runner: Runner
) -> tuple[StageResult, pd.Index, Kept]:
    try:
        try:
            kept = stage.prepare(n, snapshots)
        except ValueError as error:
            raise StageFailed(str(error)) from error
        message, solved = runner(n, stage, snapshots)
    except StageFailed as error:
        return StageResult(stage, "failed", str(error)), snapshots, {}
    # A solver may hold the model, which then cannot be copied, and it is large.
    n._model = None
    return StageResult(stage, "ok", message, n), solved, kept
