"""Changes that the agent proposes, on a copy of the network until the human decides."""

from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

import numpy as np
import pandas as pd
import pypsa

from pypsa_gui.core import grid, parts
from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import Json, Value


class ValueChange(TypedDict):
    attribute: str
    before: Value
    after: Value
    """The mean, if the value is a time series."""
    series_before: bool
    series_after: bool


class Change(TypedDict):
    kind: Literal["added", "changed", "removed"]
    type: ComponentType
    name: str
    values: list[ValueChange]
    """Only for a changed component."""


class Counts(TypedDict):
    added: int
    changed: int
    removed: int


class ProposalInfo(TypedDict):
    id: int
    version: int
    """Changes with each step of the agent, and when the network below changes."""
    title: str
    then: str | None
    """What the agent wants to do once the human has applied the changes."""
    is_complete: bool
    """False while the agent still adds to it."""
    steps: list[str]
    dropped: list[str]
    """Steps that do not fit now, because the human has changed the network."""
    counts: Counts


@dataclass
class ProposedStep:
    action: str
    arguments: Json
    summary: str
    before: pypsa.Network
    problem: str | None = None
    """Why it does not fit the network of the human now."""


@dataclass
class Decision:
    proposal_id: int
    applied: bool
    then: str | None
    dropped: list[str]


@dataclass
class Proposal:
    id: int
    base_id: int
    """The state of the network that the draft starts from."""
    network: pypsa.Network
    state_id: int
    title: str | None = None
    then: str | None = None
    steps: list[ProposedStep] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)

    @property
    def fitting(self) -> list[str]:
        return [step.summary for step in self.steps if step.problem is None]

    @property
    def dropped(self) -> list[str]:
        return [f"{s.summary}: {s.problem}" for s in self.steps if s.problem]

    @property
    def headline(self) -> str:
        steps = self.fitting
        if self.title or not steps:
            return self.title or "Changes of the agent"
        others = len(steps) - 1
        more = f" and {others} more step{'s' * (others > 1)}" if others else ""
        return steps[0] + more

    def info(self) -> ProposalInfo:
        kinds = [change["kind"] for change in self.changes]
        return {
            "id": self.id,
            "version": self.state_id,
            "title": self.headline,
            "then": self.then,
            "is_complete": self.title is not None,
            "steps": self.fitting,
            "dropped": self.dropped,
            "counts": {
                "added": kinds.count("added"),
                "changed": kinds.count("changed"),
                "removed": kinds.count("removed"),
            },
        }


def compare(old: pypsa.Network, new: pypsa.Network) -> list[Change]:
    """What differs in the input values. A renamed component is removed and added.

    What differs in several scenarios counts once, with the values of the first.
    """
    found: dict[tuple[str, str, str], Change] = {}
    for name in new.scenarios if new.has_scenarios else [None]:
        a, b = parts.one_scenario(old, name), parts.one_scenario(new, name)
        for change in compare_simple(a, b):
            key = change["kind"], change["type"], change["name"]
            found.setdefault(key, change)
    return list(found.values())


def same_parts(old: pypsa.Network, new: pypsa.Network) -> bool:
    return (
        parts.scenarios(old) == parts.scenarios(new)
        and parts.periods(old) == parts.periods(new)
        and old.snapshots.equals(new.snapshots)
    )


def compare_simple(old: pypsa.Network, new: pypsa.Network) -> list[Change]:
    changes: list[Change] = []
    for type_ in CATALOGUE:
        before = grid.components(old, type_).static.index
        after = grid.components(new, type_).static.index
        values = changed_values(old, new, type_, before.intersection(after))
        changes += [
            *(entry("added", type_, name) for name in after.difference(before, False)),
            *(entry("changed", type_, name, v) for name, v in values.items()),
            *(
                entry("removed", type_, name)
                for name in before.difference(after, False)
            ),
        ]
    return changes


def entry(
    kind: Literal["added", "changed", "removed"],
    type_: ComponentType,
    name: str,
    values: list[ValueChange] | None = None,
) -> Change:
    return {"kind": kind, "type": type_, "name": name, "values": values or []}


def changed_values(
    old: pypsa.Network, new: pypsa.Network, type_: ComponentType, names: pd.Index
) -> dict[str, list[ValueChange]]:
    found: dict[str, list[ValueChange]] = {}
    attrs = grid.inputs(new, type_)
    for attr in attrs.index.drop("name", errors="ignore"):
        default = attrs.at[attr, "default"]
        varying = bool(attrs.at[attr, "varying"])
        a, a_series = column(old, type_, attr, names, default, varying)
        b, b_series = column(new, type_, attr, names, default, varying)
        differs = ~same(a, b)
        both = a_series.columns.intersection(b_series.columns)
        if a_series.index.equals(b_series.index):
            moved = ~same(a_series[both], b_series[both]).all(axis=0)
        else:
            # New investment periods repeat the series, which does not change them.
            moved = ~np.isclose(a_series[both].mean(), b_series[both].mean())
        in_a, in_b = names.isin(a_series.columns), names.isin(b_series.columns)
        # The constant value does not count where there is a time series.
        differs = np.where(in_a & in_b, names.isin(both[moved]), differs)
        differs = differs | (in_a != in_b)
        for name in names[differs.astype(bool)]:
            is_old, is_new = name in a_series, name in b_series
            found.setdefault(name, []).append(
                {
                    "attribute": str(attr),
                    "before": grid.to_json(
                        a_series[name].mean() if is_old else a[name]
                    ),
                    "after": grid.to_json(b_series[name].mean() if is_new else b[name]),
                    "series_before": is_old,
                    "series_after": is_new,
                }
            )
    return found


def column(
    n: pypsa.Network,
    type_: ComponentType,
    attr: str,
    names: pd.Index,
    default: Any,
    varying: bool,
) -> tuple[pd.Series, pd.DataFrame]:
    """The constant values and the time series of an attribute."""
    c = grid.components(n, type_)
    table = c.static
    constant = (
        table.loc[names, attr] if attr in table else pd.Series(default, index=names)
    )
    if not varying or attr not in c.dynamic:
        return constant, pd.DataFrame(index=n.snapshots)
    series = c.dynamic[attr]
    return constant, series[series.columns.intersection(names)]


def same(a: Any, b: Any) -> np.ndarray:
    return np.asarray((a == b).fillna(False) | (a.isna() & b.isna()), dtype=bool)
