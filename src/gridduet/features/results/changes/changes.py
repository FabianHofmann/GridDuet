"""Say in words what differs between two cases, from the inputs to the results.

Both are simple networks, each with one scenario and one period. They can also be
parts of different networks. The sentences go from
the cause to its effects: inputs, costs, supply, capacities, prices and the grid. Before
the first run, there are only the inputs.
"""

import weakref
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any, Literal, TypedDict, cast

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import overrides, proposal, settings
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import Amount, components, snapshot_label, to_json
from gridduet.features.results import units
from gridduet.features.results.explain.explain import explain
from gridduet.features.results.explain.marginal import tolerance
from gridduet.features.results.explain.wording import (
    SAME,
    Finding,
    finding,
    listed,
    money,
    size,
)
from gridduet.features.results.facts import GRID, Facts, active, facts
from gridduet.features.results.statistics import main_kind
from gridduet.features.results.tables import output

MOST = 5
"""So many findings of each topic."""
MOST_INPUTS = 12
SMALL = 0.005
"""Shares of the whole that are not worth a sentence."""
ADDS_UP = ("p_set", "p_nom", "s_nom", "e_nom", "p_nom_max", "s_nom_max", "e_nom_max")
"""The sum says more than the mean. For all others, it says nothing."""

Topic = Literal["inputs", "costs", "supply", "capacity", "prices", "grid"]


class TopicChanges(TypedDict):
    topic: Topic
    findings: list[Finding]
    left_out: int
    """How many smaller changes there are."""


class ElementChange(TypedDict):
    type: ComponentType
    name: str
    before: Amount
    """A bus has its mean price, and a branch the mean share of its capacity in use."""
    after: Amount
    unit: str | None
    """What the price is for, such as MWh. Prices for different units do not compare."""


class Changes(TypedDict):
    topics: list[TopicChanges]
    """Those in which something has changed, from the cause to its effects."""
    elements: list[ElementChange]
    """What the network can show in colours, if it is in both cases."""
    note: str
    """What is missing, and why."""


@dataclass
class Side:
    """One of the two cases."""

    n: pypsa.Network
    """The results, which also have the inputs that they come from."""
    period: int | None = None

    @cached_property
    def known(self) -> Facts:
        return facts(self.n)

    @cached_property
    def hours(self) -> np.ndarray:
        return self.n.snapshot_weightings.generators.to_numpy(float)

    def by_technology(self, values: pd.Series, kind: str | None = None) -> pd.Series:
        """The sum of each technology, also of only what is at one kind of bus."""
        rows = self.known.rows
        chosen = rows.type != "Bus"
        if kind is not None:
            chosen &= (rows.bus_carrier == kind) & ~rows.type.isin(GRID)
        labels = self.known.shown_carrier[chosen]
        return values[chosen].groupby(labels).sum(min_count=1).dropna()


def way(before: float, after: float) -> str:
    """How much it changes in percent, if that says something."""
    if before == 0 or not np.isfinite(before + after) or before * after < 0:
        return ""
    share = 100 * (after - before) / abs(before)
    if abs(share) < 1 or abs(share) > 1000:
        return ""
    return f" ({share:+.0f} %)"


def rises(before: float, after: float, plural: bool = False) -> str:
    verb = "rise" if after > before else "fall"
    return verb if plural else f"{verb}s"


def paired(before: pd.Series, after: pd.Series, fill: float | None = 0.0) -> Any:
    """Both next to each other, the largest change first."""
    table = pd.DataFrame({"before": before, "after": after})
    table = table.dropna() if fill is None else table.fillna(fill)
    table["change"] = table.after - table.before
    return table.reindex(table.change.abs().sort_values(ascending=False).index)


def explain_changes(old: Side, new: Side, is_solved: bool, limit: int) -> Changes:
    topics: list[tuple[Topic, list[Finding], int]] = [("inputs", *of_inputs(old, new))]
    if is_solved:
        kind = main_kind(new.n)
        old_kind = kind if kind in set(old.n.buses.carrier) else main_kind(old.n)
        topics += [
            ("costs", *of_costs(old, new)),
            ("supply", *of_supply(old, new, (old_kind, kind))),
            ("capacity", *of_capacity(old, new)),
            ("prices", *of_prices(old, new, kind)),
            ("grid", *of_grid(old, new)),
        ]
    drawn = elements(old, new, limit) if is_solved else []
    note = ""
    if is_solved and not (old.known.has_prices and new.known.has_prices):
        note = (
            "There are no prices to compare, because units are on or off, or built as "
            "a whole."
        )
    elif is_solved and not drawn:
        note = "The two have no buses and no branches in common."
    return {
        "topics": [
            {"topic": topic, "findings": found, "left_out": left}
            for topic, found, left in topics
            if found
        ],
        "elements": drawn,
        "note": note,
    }


def of_inputs(before: Side, after: Side) -> tuple[list[Finding], int]:
    """Changes of the same attribute of the same technology in one sentence."""
    old, new = before.n, after.n
    groups: dict[tuple[str, ...], list[Any]] = {}
    for change in proposal.compare_simple(old, new):
        type_, name = change["type"], change["name"]
        n = old if change["kind"] == "removed" else new
        static = components(n, type_).static
        carrier = str(static.at[name, "carrier"]) if "carrier" in static else ""
        if change["kind"] != "changed":
            key = (change["kind"], type_, carrier)
            groups.setdefault(key, []).append((name, None, None))
        for value in change["values"]:
            groups.setdefault(
                ("changed", type_, carrier, value["attribute"]), []
            ).append((name, value["before"], value["after"]))
    causes = [*of_rules(before, after), *of_periods(before, after)]
    found = [(np.inf, each) for each in causes]
    for (kind, type_, carrier, *attribute), given in groups.items():
        what = about(type_, carrier, [name for name, *_ in given])
        refs = [(type_, name) for name, *_ in given[:3]]
        if kind != "changed":
            text = f"{what} {'is' if len(given) == 1 else 'are'} {WORDS[kind]}."
            found.append((np.inf, finding(text, refs)))
            continue
        weight, text = of_values(attribute[0], what, given)
        found.append((weight, finding(text, refs)))
    found.sort(key=lambda each: -each[0])
    return [each for _, each in found[:MOST_INPUTS]], max(0, len(found) - MOST_INPUTS)


def of_rules(before: Side, after: Side) -> list[Finding]:
    """Custom constraints with the values that they read, and optimization settings."""
    old, new = before.n, after.n
    words = {"added": "is new", "changed": "changes", "removed": "is gone"}
    found = [
        f"The custom constraint {each['name']} {words[each['kind']]}."
        for each in overrides.compare(old, new)
    ]
    # Values of a constraint that is new say nothing more.
    known = overrides.columns(old)
    values = [each["parameter"] for each in overrides.compare_values(old, new)]
    names = [name for name in dict.fromkeys(values) if name in known]
    found += [f"The values of {name} change." for name in names]
    found += [f"{text}." for text in settings.changes(old, new)]
    return [finding(text) for text in found]


def of_periods(before: Side, after: Side) -> list[Finding]:
    """What belongs to a period or to all of a network, and not to a component."""
    found = []
    old, new = before.n.snapshot_weightings, after.n.snapshot_weightings
    if not old.index.equals(new.index):
        a, b = span(before.n), span(after.n)
        found.append(finding(f"The snapshots are others: {b}, instead of {a}."))
    if not np.isclose(old.generators.sum(), new.generators.sum()):
        a, b = distinct(old.generators.sum(), new.generators.sum())
        found.append(finding(f"The snapshots stand for {b} hours, instead of {a}."))
    if not np.isclose(old.objective.sum(), new.objective.sum()):
        a, b = distinct(old.objective.sum(), new.objective.sum())
        found.append(
            finding(f"In the costs, the snapshots count for {b} hours, instead of {a}.")
        )
    if before.period == after.period:
        return found
    for side in (before, after):
        limits = components(side.n, "GlobalConstraint").static
        if "investment_period" not in limits:
            continue
        for name, row in limits[limits.investment_period == side.period].iterrows():
            text = f"The limit {name} of {size(row.constant)} holds only in"
            refs = [("GlobalConstraint", str(name))]
            found.append(finding(f"{text} {side.period}.", refs))
    return found


def span(n: pypsa.Network) -> str:
    """The time that the snapshots of a network cover."""
    count, ends = len(n.snapshots), (n.snapshots[0], n.snapshots[-1])
    first, last = (snapshot_label(end) for end in ends)
    return f"{count:,} from {first} to {last}" if count > 1 else first


def distinct(before: float, after: float) -> tuple[str, str]:
    """Both with so many digits that they differ."""
    if size(before) != size(after):
        return size(before), size(after)
    for digits in range(3, 13):
        texts = f"{before:,.{digits}g}", f"{after:,.{digits}g}"
        if texts[0] != texts[1]:
            return texts
    return texts


WORDS = {"added": "new", "removed": "gone"}
PLURALS = {"Line": "lines", "Transformer": "transformers"}
"""What has no carrier of its own is called by its type."""


def about(type_: str, carrier: str, names: Sequence[str]) -> str:
    if len(names) <= 3:
        return listed(list(names))
    plural = CATALOGUE[type_].plural.replace("_", " ")  # type: ignore[index]
    return f"{len(names):,} {plural}{f' ({carrier})' if carrier else ''}"


def of_values(attribute: str, what: str, given: Sequence[Any]) -> tuple[float, str]:
    if attribute == "active":
        # Such as what is built in a later period.
        texts = []
        for there, one, many in (
            (True, "comes in", "come in"),
            (False, "is out", "are out"),
        ):
            names = [name for name, _, b in given if bool(b) == there]
            if names:
                texts.append(f"{listed(names)} {one if len(names) == 1 else many}")
        return 2.0, f"{', and '.join(texts)}."
    pairs = [(number(a), number(b)) for _, a, b in given]
    if any(a is None or b is None for a, b in pairs):
        values = {(str(a), str(b)) for _, a, b in given}
        if len(values) > 1:
            return 0.5, f"{attribute} of {what} changes."
        before, after = values.pop()
        words = f"from {before or 'nothing'} to {after or 'nothing'}"
        return 1.0, f"{attribute} of {what} changes {words}."
    table = np.array(pairs, dtype=float)
    with np.errstate(invalid="ignore"):
        adds_up = attribute in ADDS_UP
        before, after = table.sum(axis=0) if adds_up else table.mean(axis=0)
    how = (" in all" if adds_up else " on average") if len(given) > 1 else ""
    if before == after or np.isclose(before, after, rtol=1e-9, atol=0):
        return 0.1, f"{attribute} of {what} changes, but not{how or ' on average'}."
    a, b = distinct(before, after)
    text = (
        f"{attribute} of {what} {rises(before, after)} from {a} to "
        f"{b}{how}{way(before, after)}."
    )
    largest = max(abs(before), abs(after))
    return float(abs(after - before) / largest) if np.isfinite(largest) else 1.0, text


def number(value: Any) -> float | None:
    """A limit can be infinite, which JSON has as a text."""
    if isinstance(value, bool):
        return None
    if value in {"inf", "-inf"}:
        return float(value)
    return float(value) if isinstance(value, int | float) else None


def of_costs(before: Side, after: Side) -> tuple[list[Finding], int]:
    costs = paired(
        before.by_technology(before.known.total_cost),
        after.by_technology(after.known.total_cost),
    )
    old, new = float(costs.before.sum()), float(costs.after.sum())
    whole = max(abs(old), abs(new))
    if whole == 0 or abs(new - old) <= 1e-6 * whole:
        return [], 0
    text = (
        f"The total cost {rises(old, new)} by {size(abs(new - old))} to {size(new)}"
        f"{way(old, new)}."
    )
    shown = costs[costs.change.abs() > SMALL * whole]
    names = [
        f"{name} {signed(row.change)}" for name, row in shown.head(MOST).iterrows()
    ]
    found = [finding(text)]
    if len(names) > 1 or (len(names) == 1 and len(costs) > 1):
        found.append(finding(f"By technology: {', '.join(names)}."))
    return found, max(0, len(shown) - MOST)


def signed(value: float) -> str:
    return f"{'+' if value > 0 else '-'}{size(abs(value))}"


def unit_at(side: Side, kind: str) -> str:
    rows = side.known.rows
    return units.common(rows.unit[rows.bus_carrier == kind])


def of_supply(
    before: Side, after: Side, kinds: tuple[str, str]
) -> tuple[list[Finding], int]:
    """What gives more or less energy, and what takes it.

    What two networks call their main energy carrier can differ, and so can its unit.
    """
    unit = unit_at(after, kinds[1])
    factor = units.factor(unit_at(before, kinds[0]), unit)
    if factor is None:
        return [], 0
    tables = {
        word: paired(
            before.by_technology(getattr(before.known, name), kinds[0]) * factor,
            after.by_technology(getattr(after.known, name), kinds[1]),
        )
        for word, name in (("gives", "supply"), ("takes", "withdrawal"))
    }
    whole = max(tables["takes"].before.sum(), tables["takes"].after.sum())
    found: list[tuple[float, Finding]] = []
    for word, table in tables.items():
        for name, row in table[table.change.abs() > SMALL * whole].iterrows():
            more = "more" if row.change > 0 else "less"
            text = (
                f"{name} {word} {size(abs(row.change))} {unit} {more}, "
                f"{size(row.after)} {unit} in all{way(row.before, row.after)}."
            )
            found.append((abs(row.change), finding(text)))
    found.sort(key=lambda each: -each[0])
    return [each for _, each in found[:MOST]], max(0, len(found) - MOST)


def of_capacity(before: Side, after: Side) -> tuple[list[Finding], int]:
    old, new = before.known, after.known
    now = sized(new)
    table = paired(converted(sized(old), now), now)
    near = table[["before", "after"]].abs().max(axis=1).map(tolerance)
    table = table[table.change.abs() > near + 1e-3 * table.before.abs()]
    stored = {*old.rows.unit, *new.rows.unit}
    found = [
        finding(
            f"The {'storage' if unit in stored else 'capacity'} of "
            f"{PLURALS.get(str(name), name)} {rises(row.before, row.after)} from "
            f"{size(row.before)} to {size(row.after)} {unit}"
            f"{way(row.before, row.after)}."
        )
        for (name, unit), row in table.head(MOST).iterrows()
    ]
    return found, max(0, len(table) - MOST)


def converted(old: pd.Series, new: pd.Series) -> pd.Series:
    """The capacities in the units of another network, as far as they convert."""

    def target(name: str, unit: str) -> tuple[str, float]:
        """Another network can also have the technology in several units."""
        known = [cast(tuple[str, str], key) for key in new.index]
        others = [other for n, other in known if n == name]
        others += [other for _, other in known]
        for other in [unit, *others] if unit in others else others:
            ends = [
                each if each.endswith("h") else f"{each}h" for each in (unit, other)
            ]
            factor = None if "/" in unit + other else units.factor(ends[0], ends[1])
            if factor is not None and unit.endswith("h") == other.endswith("h"):
                return other, factor
        return unit, 1.0

    found: dict[tuple[str, str], float] = {}
    for key, value in old.items():
        name, unit = cast(tuple[str, str], key)
        other, factor = target(name, unit)
        found[name, other] = found.get((name, other), 0.0) + value * factor
    if not found:
        return old
    return pd.Series(found.values(), index=pd.MultiIndex.from_tuples(found))


def sized(known: Facts) -> pd.Series:
    """The capacity of each technology, and of stores the energy that fits in."""
    rows = known.rows
    at_first = rows.port.isin(("", "0")) & rows.type.map(
        lambda type_: CATALOGUE[type_].capacity is not None
    )
    parts = []
    for values, is_energy in ((known.capacity, False), (known.storage_capacity, True)):
        chosen = at_first & values.notna() & ((rows.type == "Store") == is_energy)
        unit = rows.unit[chosen] if is_energy else rows.unit[chosen].map(units.rate)
        keys = [known.shown_carrier[chosen].to_numpy(), unit.to_numpy()]
        parts.append(values[chosen].groupby(keys).sum())
    return pd.concat([part for part in parts if len(part)] or parts)


def mean_prices(side: Side) -> pd.Series:
    prices = side.known.price
    return prices[side.known.rows.type == "Bus"].droplevel([0, 2]).dropna()


def both_prices(before: Side, after: Side) -> Any:
    """The mean price of each bus in both, for the same unit."""
    old, new = mean_prices(before), mean_prices(after)
    names = old.index.intersection(new.index)
    amounts = [
        units.of_buses(side.n, side.n.buses.index.to_series())[names]
        for side in (before, after)
    ]
    factors = pd.Series(
        [units.factor(a, b) for a, b in zip(*amounts, strict=True)],
        index=names,
        dtype=float,
    )
    return paired(old[names] / factors, new[names], None)


def of_prices(before: Side, after: Side, kind: str) -> tuple[list[Finding], int]:
    if not (before.known.has_prices and after.known.has_prices):
        return [], 0
    is_kind = after.n.buses.carrier == kind
    table = both_prices(before, after)
    table = table[is_kind.reindex(table.index, fill_value=False)]
    if table.empty:
        return [], 0
    old, new = float(table.before.mean()), float(table.after.mean())
    found: list[Finding] = []
    if abs(new - old) > SAME:
        where = str(table.index[0]) if len(table) == 1 else f"{len(table)} {kind} buses"
        text = (
            f"The mean price in {where.strip()} {rises(old, new)} by "
            f"{money(abs(new - old))} to {money(new)}{way(old, new)}."
        )
        found.append(finding(text))
    low, high = table.change.idxmin(), table.change.idxmax()
    if table.change[high] - table.change[low] > SAME:
        refs = [("Bus", str(high)), ("Bus", str(low))]
        text = (
            f"It changes most upwards in {high}, {with_sign(table.change[high])}, and "
            f"most downwards in {low}, {with_sign(table.change[low])}."
            if table.change[high] > SAME and table.change[low] < -SAME
            else f"The change goes from {with_sign(table.change[low])} in {low} to "
            f"{with_sign(table.change[high])} in {high}."
        )
        found.append(finding(text, refs))
    if found:
        found += of_setters(before, after)
    return found, 0


def with_sign(value: float) -> str:
    return f"{'+' if value > 0 else '-' if value < 0 else ''}{money(abs(value))}"


def of_setters(before: Side, after: Side) -> list[Finding]:
    """What sets the price more or less often, which is why it changes."""
    shares = []
    for side in (before, after):
        price = explain(side.n, side.n, None, None, None)["price"]
        setters = price["setters"] if price else []
        keys = pd.MultiIndex.from_tuples(
            [(x["type"], x["name"]) for x in setters] or [("", "")]
        )
        values = [float(x["share"] or 0) for x in setters] or [0.0]
        shares.append(pd.Series(values, index=keys))
    table = paired(shares[0], shares[1])
    table = table[table.change.abs() >= 0.1]
    return [
        finding(
            f"{name} sets the price in {100 * row.after:.0f} % of the time, instead "
            f"of {100 * row.before:.0f} %.",
            [(type_, name)],
        )
        for (type_, name), row in table.head(3).iterrows()
    ]


_known: dict[int, pd.DataFrame] = {}


def loading(side: Side) -> pd.DataFrame:
    """Of each branch the mean share in use, and the share of time it is full.

    Kept as long as the network itself, see `facts`.
    """
    key = id(side.n)
    if key not in _known:
        _known[key] = find_loading(side)
        weakref.finalize(side.n, _known.pop, key, None)
    return _known[key]


def find_loading(side: Side) -> pd.DataFrame:
    """In plain arrays, because pandas takes seconds for thousands of branches."""
    found = []
    n = side.n
    for type_, info in CATALOGUE.items():
        if info.measure is None or info.measure[0] != "loading":
            continue
        c = components(n, type_)
        # What is not built yet, or not any more, has no use to compare.
        names = active(c)
        if names.empty:
            continue
        static = c.static.loc[names]
        capacity = static[f"{info.capacity}_opt"].to_numpy(float)
        used = np.abs(output(n, type_, info.measure[1])[names].to_numpy(float))
        most = f"{str(info.capacity)[0]}_max_pu"
        near = np.array([tolerance(value) for value in capacity])
        with np.errstate(invalid="ignore"):
            is_full = used >= static[most].to_numpy(float) * capacity - near
        series = c.dynamic[most]
        varying = series.columns.intersection(names)
        at = names.get_indexer(varying)
        with np.errstate(invalid="ignore"):
            limits = series[varying].to_numpy(float) * capacity[at] - near[at]
        is_full[:, at] = used[:, at] >= limits
        is_full &= capacity > near
        hours = side.hours / side.hours.sum()
        built = np.where(capacity > near, capacity, np.nan)
        table = pd.DataFrame(
            {"use": hours @ used / built, "full": hours @ is_full},
            index=pd.MultiIndex.from_product([[type_], static.index]),
        )
        found.append(table)
    return pd.concat(found) if found else pd.DataFrame(columns=["use", "full"])


def of_grid(before: Side, after: Side) -> tuple[list[Finding], int]:
    old, new = loading(before), loading(after)
    table = paired(old.full, new.full, None)
    table = table[table.change.abs() >= 0.05]
    found = [
        finding(
            f"{name} is full in {100 * row.after:.0f} % of the time, instead of "
            f"{100 * row.before:.0f} %.",
            [(type_, name)],
        )
        for (type_, name), row in table.head(MOST).iterrows()
    ]
    return found, max(0, len(table) - MOST)


def elements(before: Side, after: Side, limit: int) -> list[ElementChange]:
    use = paired(loading(before)["use"], loading(after)["use"], None)
    found: list[ElementChange] = [
        {
            "type": type_,
            "name": name,
            "before": to_json(old),
            "after": to_json(new),
            "unit": None,
        }
        for (type_, name), old, new, _ in use.head(limit).itertuples(name=None)
    ]
    if before.known.has_prices and after.known.has_prices:
        prices = both_prices(before, after)
        amounts = units.of_buses(after.n, after.n.buses.index.to_series())
        found += [
            {
                "type": "Bus",
                "name": str(name),
                "before": to_json(old),
                "after": to_json(new),
                "unit": amounts[name],
            }
            for name, old, new, _ in prices.head(limit).itertuples(name=None)
        ]
    return found
