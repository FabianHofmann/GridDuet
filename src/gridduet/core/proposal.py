"""Changes that the agent proposes, on a copy of the network until the human decides."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import grid, groups, overrides, parts, recipe, settings, shapes
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import ActionError, Json, Value
from gridduet.core.refs import Ref
from gridduet.core.runs import Actor
from gridduet.core.selection import Rename

LEAVE_OUT = "discard_proposal"
"""The action of a step that takes some changes out of the proposal."""


class ValueChange(TypedDict):
    attribute: str
    before: Value
    after: Value
    """The mean, if the value is a time series."""
    series_before: bool
    series_after: bool
    scenario: str | None
    """Only if the change is not the same in all scenarios."""


class Change(TypedDict):
    kind: Literal["added", "changed", "removed"]
    type: ComponentType
    name: str
    values: list[ValueChange]
    """For a changed component. For an added one, what differs between scenarios."""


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
    parts: list[str]
    """New scenarios or periods, and changed groups, composites, custom constraints,
    shapes, published data or optimization settings, in words."""


@dataclass
class ProposedStep:
    action: str
    arguments: Json
    summary: str
    before: pypsa.Network
    problem: str | None = None
    """Why it does not fit the network of the human now."""
    renames: list[Rename] = field(default_factory=list)
    """What it gives another name."""
    same_as: int | None = None
    """A state with the same results as the draft has before it, if there is one."""
    actor: Actor = "agent"
    """The human can leave something out."""


@dataclass
class Decision:
    proposal_id: int
    applied: bool
    then: str | None
    dropped: list[str]
    left_out: list[str]
    """Components that the human did not want, although the agent did."""
    actor: Actor
    """Who asked for it. The human has confirmed what the agent applies."""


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
    parts: list[str] = field(default_factory=list)

    def follow(self, base: pypsa.Network) -> None:
        """Find out what differs from the network of the human."""
        self.changes = compare(base, self.network)
        self.parts = new_parts(base, self.network)

    @property
    def fitting(self) -> list[str]:
        return [step.summary for step in self.steps if step.problem is None]

    @property
    def dropped(self) -> list[str]:
        return [f"{s.summary}: {s.problem}" for s in self.steps if s.problem]

    @property
    def left_out(self) -> list[str]:
        """Which components keep what they had because the human wants it, in words."""
        now = {(change["type"], change["name"]) for change in self.changes}
        found = [
            (ref.type, ref.name)
            for step in self.steps
            if step.action == LEAVE_OUT and not step.problem and step.actor == "human"
            for ref in step.arguments["components"]
        ]
        # The agent may have proposed it again since then.
        return [
            f"{t} '{name}'" for t, name in dict.fromkeys(found) if (t, name) not in now
        ]

    @property
    def renames(self) -> list[Rename]:
        return renames_of(self.steps)

    @property
    def headline(self) -> str:
        steps = self.fitting
        is_less = any(s.action == LEAVE_OUT and not s.problem for s in self.steps)
        if self.title or not steps or is_less:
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
            "parts": self.parts,
        }


def renames_of(steps: list[ProposedStep]) -> list[Rename]:
    return [rename for step in steps if not step.problem for rename in step.renames]


def leave_out(
    base: pypsa.Network,
    draft: pypsa.Network,
    wanted: list[Ref],
    steps: list[ProposedStep],
) -> list[Ref]:
    """Give these components in the draft what they have in the network of the human.

    Returns them with all that cannot be without them.
    """
    if wanted and parts.scenarios(base) != parts.scenarios(draft):
        raise ActionError(
            "The agent changes the scenarios as well, so single changes cannot be left "
            "out. Apply or discard all of them."
        )
    renames = renames_of(steps)
    changed = {(c["type"], c["name"]): c["kind"] for c in compare(base, draft)}
    for ref in wanted:
        if (ref.type, ref.name) not in changed:
            raise ActionError(f"The agent does not change {ref.type} '{ref.name}'.")
    renamed = {old for type_, old, _ in renames if type_ == "Carrier"}
    found = with_dependents(base, draft, wanted, changed, renamed)
    # Much can refer to a name, such as shapes, selections and what is at a bus.
    for type_, old, new in renames:
        if (type_, old) in found or (type_, new) in found:
            raise ActionError(
                f"The agent gives {type_} '{old}' the new name '{new}', which cannot "
                "be left out alone. Discard all, or ask the agent to take it back."
            )
    for type_, name in found:
        restore(base, draft, type_, name)
    follow_names(draft, found, [step.renames for step in steps if not step.problem])
    return [Ref(type=type_, name=name) for type_, name in found]


def with_dependents(
    base: pypsa.Network,
    draft: pypsa.Network,
    wanted: list[Ref],
    changed: Mapping[tuple[ComponentType, str], str],
    renamed: set[str],
) -> list[tuple[ComponentType, str]]:
    """Also what cannot be without these: what is at a new bus or has a new carrier, the
    bus and the carrier of what comes back, and the rest of a composite.

    A carrier in `renamed` is still there with another name.
    """
    found = dict.fromkeys((ref.type, ref.name) for ref in wanted)
    together = [
        [part for part in members if part in changed]
        for n in (base, draft)
        for _, members in groups.instances(n).values()
    ]
    size = 0
    while size < len(found):
        size = len(found)
        gone = [n for t, n in found if t == "Bus" and changed.get((t, n)) == "added"]
        more = [ref for ref in grid.attached(draft, gone) if ref in changed]
        gone = [
            n for t, n in found if t == "Carrier" and changed.get((t, n)) == "added"
        ]
        more += [ref for ref in grid.users(draft, gone) if ref in changed]
        for type_, name in found:
            if changed.get((type_, name)) == "added" or type_ == "Carrier":
                continue
            c = grid.components(base, type_)
            row = c.static.xs(name, level="name") if base.has_scenarios else None
            table = c.static.loc[[name]] if row is None else row
            buses = pd.unique(table[grid.bus_columns(c)].to_numpy().ravel())
            more += [("Bus", b) for b in buses if changed.get(("Bus", b)) == "removed"]
            if "carrier" in table:
                more += [
                    ("Carrier", carrier)
                    for carrier in table.carrier.unique()
                    if changed.get(("Carrier", carrier)) == "removed"
                    and carrier not in renamed
                ]
        for members in together:
            if not found.keys().isdisjoint(members):
                more += members
        found.update(dict.fromkeys(more))
    return list(found)


def follow_names(
    draft: pypsa.Network,
    restored: list[tuple[ComponentType, str]],
    renames: list[list[Rename]],
) -> None:
    """Give what was restored the present names of its labels and its carrier.

    `renames` has those of each step, which can swap two names.
    """
    labels = groups.custom(draft)
    for type_ in dict.fromkeys(type_ for type_, _ in restored):
        static = grid.components(draft, type_).static
        names = [name for t, name in restored if t == type_]
        rows = static.index.get_level_values("name").isin(names)
        followed = [group for group in labels if group in static]
        if type_ != "Carrier" and "carrier" in static:
            followed.append("carrier")
        for column in followed:
            kind = "Carrier" if column == "carrier" else column
            values = static.loc[rows, column]
            for step in renames:
                new = {before: after for k, before, after in step if k == kind}
                values = values.map(lambda value, new=new: new.get(value, value))
            if column != "carrier":
                values = values.where(values.isin(groups.labels_of(draft, column)), "")
            static.loc[rows, column] = values


def restore(
    base: pypsa.Network, draft: pypsa.Network, type_: ComponentType, name: str
) -> None:
    """Exactly as in the other network, or away if it is not there."""
    old, new = grid.components(base, type_), grid.components(draft, type_)

    def without(index: pd.Index) -> Any:
        return index.get_level_values("name") != name

    own = old.static[~without(old.static.index)]
    # Such as the third bus of a link that the agent has added.
    missing = new.static.columns.difference(old.static.columns)
    own = own.reindex(columns=new.static.columns)
    for column in missing:
        known = column in new.defaults.index
        own[column] = new.defaults.at[column, "default"] if known else ""
    order = new.static.index
    static = new.static[without(order)]
    if own.empty:
        static.index.name = order.name
        new.static = static
    else:
        both = pd.concat([static, own])
        both = both.astype(new.static.dtypes)
        new.static = both.reindex(order.union(both.index, sort=False))
    for attr in set(new.dynamic) & set(old.dynamic):
        table, before = new.dynamic[attr], old.dynamic[attr]
        kept = table.loc[:, without(table.columns)]
        series = before.loc[:, ~without(before.columns)]
        if series.empty and len(kept.columns) == len(table.columns):
            continue
        if not series.empty and not table.index.equals(before.index):
            raise ActionError(
                f"The snapshots change as well, so {type_} '{name}' cannot be left out."
            )
        joined_ = pd.concat([kept, series], axis=1) if not series.empty else kept
        joined_.columns.names = table.columns.names
        new.dynamic[attr] = joined_


Key = tuple[Literal["added", "changed", "removed"], ComponentType, str]


def compare(old: pypsa.Network, new: pypsa.Network) -> list[Change]:
    """What differs in the input values. A renamed component is removed and added."""
    if not new.has_scenarios:
        return compare_simple(old, new)
    names = list(new.scenarios)
    drafts = {name: parts.one_scenario(new, name) for name in names}
    found: dict[Key, Change] = {}
    values: dict[Key, dict[str, list[ValueChange]]] = {}
    for scenario, draft in drafts.items():
        for change in compare_simple(parts.one_scenario(old, scenario), draft):
            key = change["kind"], change["type"], change["name"]
            found.setdefault(key, change)
            by_attribute = values.setdefault(key, {})
            for value in change["values"]:
                same = by_attribute.setdefault(value["attribute"], [])
                same.append({**value, "scenario": scenario})
    for key, by_attribute in values.items():
        found[key]["values"] = [
            value for given in by_attribute.values() for value in joined(given, names)
        ]
    for type_ in CATALOGUE:
        added = pd.Index([key[2] for key in found if key[:2] == ("added", type_)])
        if added.empty:
            continue
        first = drafts[names[0]]
        differing: dict[tuple[str, str], list[ValueChange]] = {}
        for scenario in names[1:]:
            changed = changed_values(first, drafts[scenario], type_, added)
            for name, own in changed.items():
                for value in own:
                    differing.setdefault((name, value["attribute"]), []).append(
                        {**value, "scenario": scenario}
                    )
        for (name, _), given in differing.items():
            start: ValueChange = {
                **given[0],
                "after": given[0]["before"],
                "series_after": given[0]["series_before"],
                "scenario": names[0],
            }
            found["added", type_, name]["values"] += [start, *given]
    return list(found.values())


def joined(values: list[ValueChange], scenarios: list[str]) -> list[ValueChange]:
    """One entry if the change is the same in all scenarios."""
    first: ValueChange = {**values[0], "scenario": None}
    is_same = all({**value, "scenario": None} == first for value in values)
    return [first] if is_same and len(values) == len(scenarios) else values


def new_parts(old: pypsa.Network, new: pypsa.Network) -> list[str]:
    found = []
    scenarios, periods = parts.scenarios(new), parts.periods(new)
    if scenarios != parts.scenarios(old):
        shares = (f"{s['name']} {s['weight']:.4g}" for s in scenarios)
        found.append(f"Scenarios with their probability: {', '.join(shares)}")
    if periods != parts.periods(old):
        texts = (
            f"{p['year']} ({p['years']:g} years, weight {p['weight']:.4g})"
            for p in periods
        )
        found.append(f"Investment periods: {', '.join(texts)}")
    found += groups.changes(old, new) + overrides.changes(old, new)
    found += shapes.changes(old, new) + recipe.changes(old, new)
    return found + settings.changes(old, new)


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
    candidates = differing(old, new, type_, names)
    for attr in attrs.index.drop("name", errors="ignore"):
        if attr not in candidates:
            continue
        default = attrs.at[attr, "default"]
        varying = bool(attrs.at[attr, "varying"])
        a, a_series = column(old, type_, attr, names, default, varying)
        b, b_series = column(new, type_, attr, names, default, varying)
        differs = ~same(a, b)
        both = a_series.columns.intersection(b_series.columns)
        if a_series.index.equals(b_series.index):
            moved = ~same(a_series[both], b_series[both]).all(axis=0)
        elif len(a_series) == len(b_series):
            # Another network can have the same hours of another year.
            moved_there = b_series[both].set_axis(a_series.index)
            moved = ~same(a_series[both], moved_there).all(axis=0)
        elif len(common := shared(a_series.index, b_series.index)):
            moved = ~same(a_series.loc[common, both], b_series.loc[common, both]).all(
                axis=0
            )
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
                    "scenario": None,
                }
            )
    return found


def differing(
    old: pypsa.Network, new: pypsa.Network, type_: ComponentType, names: pd.Index
) -> set[str]:
    """The attributes that may differ. Most do not, and this finds out much faster.

    Whole tables are compared, without a look at what the values mean. So the same value
    can count as different here, but never the other way round.
    """
    if names.empty:
        return set()
    a, b = grid.components(old, type_), grid.components(new, type_)
    one, other = a.static.loc[names], b.static.loc[names]
    found = {
        attr
        for attr in one.columns.union(other.columns)
        if attr not in one or attr not in other or not one[attr].equals(other[attr])
    }
    return found | {
        attr
        for attr in {*a.dynamic, *b.dynamic}
        if attr not in a.dynamic
        or attr not in b.dynamic
        or not a.dynamic[attr].equals(b.dynamic[attr])
    }


def shared(a: pd.Index, b: pd.Index) -> pd.Index:
    """The snapshots that both have, if they are of the same kind."""
    return a.intersection(b) if a.nlevels == b.nlevels and a.dtype == b.dtype else a[:0]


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
