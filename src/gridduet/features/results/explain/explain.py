"""Say in words what drives a result, with the components that are behind it."""

import math
import threading
import weakref
from collections import OrderedDict
from collections.abc import Sequence
from typing import Literal, TypedDict, cast

import pandas as pd
import pypsa

from gridduet.core import groups
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import (
    ActionError,
    Json,
    bus_attributes,
    components,
    names,
    snapshot_label,
)
from gridduet.core.refs import Shown
from gridduet.features.results.explain.capacity import Capacity
from gridduet.features.results.explain.marginal import CONVERTERS, ONE_PORT, PASSIVE
from gridduet.features.results.explain.operation import Operation
from gridduet.features.results.explain.price import Price, PriceDrivers
from gridduet.features.results.explain.solution import Solution
from gridduet.features.results.explain.wording import (
    Finding,
    finding,
    listed,
    size,
)
from gridduet.features.results.limits import limits as limits_of
from gridduet.features.results.limits import prices as prices_of
from gridduet.features.results.limits import unit_of
from gridduet.features.results.statistics import main_kind
from gridduet.features.results.tables import output

MOST_COMPONENTS = 6
NOTHING = 1e-7
"""A smaller price of a limit comes from the tolerance of the solver. It can be small,
as in millions for each tonne."""
NO_PLACE = {"Bus", "Load", "Carrier", "GlobalConstraint"}
Topic = Literal["price", "operation", "capacity"]


class About(TypedDict):
    type: ComponentType
    name: str
    topic: Topic
    findings: list[Finding]


class Explained(TypedDict):
    snapshot: str | None
    """None for the whole period."""
    title: str
    price: PriceDrivers | None
    """What sets the price where the components are. None without prices."""
    components: list[About]
    """What drives each component, the largest first."""
    left_out: int
    """How many more components there are."""
    note: str


def explain(
    n: pypsa.Network,
    colors: pypsa.Network,
    chosen: Sequence[Shown] | None,
    bus_carrier: str | None,
    index: int | None,
) -> Json:
    if index is not None and index >= len(n.snapshots):
        raise ActionError(f"There are only {len(n.snapshots)} snapshots.")
    return Explainer(Solution(n, colors)).explain(chosen, bus_carrier, index)


def about_limit(solution: Solution, name: str) -> str:
    """Whether a limit binds, and what it costs."""
    n = solution.n
    limit = cast(pd.Series, limits_of(n).loc[name])
    price = float(prices_of(n)[name])
    unit = unit_of(n, limit)
    year = limit.investment_period
    if solution.has_prices and pd.isna(price) and pd.notna(year):
        return f"The limit {name} holds only in {year:.0f}."
    if pd.isna(price) or not solution.has_prices:
        return f"The run has no price of the limit {name}."
    if abs(price) < NOTHING:
        return f"The limit {name} does not bind, so another one would change nothing."
    words = "more" if limit.sense == ">=" else "less"
    does = "cost" if price > 0 else "save"
    # Two digits, also of a small one.
    digits = max(2, 1 - math.floor(math.log10(abs(price))))
    value = f"{abs(price):,.{digits}f}"
    amount = size(float(limit.constant))
    return (
        f"The limit {name} of {amount} {unit} binds. One {unit} {words} "
        f"would {does} {value}, which is its price."
    )


KEPT = 50
_known: dict[int, OrderedDict[str, Json]] = {}
_one_at_a_time = threading.Lock()


def explain_kept(
    n: pypsa.Network,
    colors: pypsa.Network,
    chosen: Sequence[Shown] | None,
    bus_carrier: str | None,
    index: int | None,
) -> Json:
    """The same as `explain`, which keeps its answers as long as the network itself.

    Results do not change once they are there. It needs no lock of the session.
    """
    refs = [(ref.type, ref.name) for ref in chosen or []]
    paint = colors.carriers.color.to_dict()
    key = repr((refs, bus_carrier, index, paint))
    # Whoever asks for the same meanwhile gets this answer, too.
    with _one_at_a_time:
        if id(n) not in _known:
            _known[id(n)] = OrderedDict()
            weakref.finalize(n, _known.pop, id(n), None)
        answers = _known[id(n)]
        if key not in answers:
            answers[key] = explain(n, colors, chosen, bus_carrier, index)
        answers.move_to_end(key)
        while len(answers) > KEPT:
            answers.popitem(last=False)
        return answers[key]


class Explainer:
    """Puts together what the components of a selection are asked about."""

    def __init__(self, solution: Solution) -> None:
        self.solution = solution

    def explain(
        self, chosen: Sequence[Shown] | None, bus_carrier: str | None, t: int | None
    ) -> Json:
        limits = [ref.name for ref in chosen or [] if ref.type == "GlobalConstraint"]
        refs = self._components(chosen or [])
        buses = self._buses(refs, bus_carrier, bool(chosen), t)
        about = [ref for ref in refs if ref[0] not in NO_PLACE]
        about.sort(key=lambda ref: -self._weight(ref, t))
        shown = [ref for ref in about if ref[0] in {*ONE_PORT, *CONVERTERS, *PASSIVE}]
        price = (
            Price(self.solution).explain(buses, t)
            if len(buses) and self.solution.has_prices
            else None
        )
        parts: list[Json] = [
            {
                "type": "GlobalConstraint",
                "name": name,
                "topic": "price",
                "findings": [finding(about_limit(self.solution, name))],
            }
            for name in limits
            if name in limits_of(self.solution.n).index
        ]
        for ref in shown[:MOST_COMPONENTS]:
            topics: list[tuple[Topic, list[Finding]]] = [
                ("operation", Operation(self.solution).explain(ref, t))
            ]
            if t is None:
                topics.append(("capacity", Capacity(self.solution).explain(ref)))
            parts += [
                {"type": ref[0], "name": ref[1], "topic": topic, "findings": found}
                for topic, found in topics
                if found
            ]
        return {
            "snapshot": None
            if t is None
            else snapshot_label(self.solution.n.snapshots[t]),
            "title": self._title(chosen, refs, buses),
            "price": price,
            "components": parts,
            "left_out": max(0, len(shown) - MOST_COMPONENTS),
            "note": ""
            if self.solution.has_prices
            else "This run has no prices, because units are on or off, or built as a "
            "whole. So it can only say what runs, and not what it is worth.",
        }

    def _components(self, chosen: Sequence[Shown]) -> list[tuple[str, str]]:
        """Single components, in place of composites and carriers."""
        found: dict[tuple[str, str], None] = {}
        parts = groups.instances(self.solution.n) if chosen else {}
        rows = self.solution.facts.rows
        for ref in chosen:
            if ref.type == "Composite":
                if ref.name not in parts:
                    continue
                found |= dict.fromkeys(
                    (part_type, name)
                    for part_type, name in parts[ref.name][1]
                    if part_type != "Bus"
                )
            elif ref.type == "Carrier":
                # An energy carrier stands for its buses, too.
                n = self.solution.n
                buses = n.buses.index[n.buses.carrier == ref.name]
                found |= dict.fromkeys(("Bus", str(name)) for name in buses)
                own = rows[(rows.carrier == ref.name) & (rows.type != "Bus")]
                found |= dict.fromkeys(zip(own.type, own.name, strict=True))
            elif ref.name in names(self.solution.n, ref.type):
                found[ref.type, ref.name] = None
        return list(found)

    def _buses(
        self,
        refs: list[tuple[str, str]],
        bus_carrier: str | None,
        is_chosen: bool,
        t: int | None,
    ) -> pd.Index:
        """Where the price is asked for: chosen buses, or those of what is chosen."""
        n = self.solution.n
        if not is_chosen:
            if bus_carrier is not None and bus_carrier not in set(n.buses.carrier):
                raise ActionError(f"No bus has the carrier '{bus_carrier}'.")
            kind = main_kind(n) if bus_carrier is None else bus_carrier
            return n.buses.index[n.buses.carrier == kind]
        buses = [name for type_, name in refs if type_ == "Bus"]
        if not buses:
            for type_, name in refs:
                static = components(n, type_).static
                if type_ in PASSIVE or type_ not in {*ONE_PORT, *CONVERTERS, "Load"}:
                    continue
                ports = [a for a in bus_attributes(n, type_) if static.at[name, a]]
                # A converter earns where it delivers.
                if type_ in CONVERTERS:
                    power, _, _ = self.solution.series((type_, name))
                    now = power.sum() if t is None else power[t]
                    ports = ports[:1] if now < 0 else ports[1:2]
                buses += [static.at[name, port] for port in ports]
        found = pd.Index(dict.fromkeys(buses), dtype=object)
        found = found[found.isin(n.buses.index)]
        kinds = n.buses.carrier.reindex(found)
        if bus_carrier in set(kinds):
            return found[(kinds == bus_carrier).to_numpy()]
        if kinds.nunique() > 1:
            main = main_kind(n)
            kind = main if main in set(kinds) else kinds.iloc[0]
            return found[(kinds == kind).to_numpy()]
        return found

    def _title(
        self,
        chosen: Sequence[Shown] | None,
        refs: list[tuple[str, str]],
        buses: pd.Index,
    ) -> str:
        if not chosen:
            return "Whole network"
        if len(chosen) == 1:
            return chosen[0].name
        return listed([ref.name for ref in chosen], 2)

    def _weight(self, ref: tuple[str, str], t: int | None) -> float:
        type_, name = ref
        info = CATALOGUE[type_]
        if info.capacity is None:
            return 0.0
        attr = "p" if type_ in {*ONE_PORT, "Process"} else "p0"
        series = output(self.solution.n, type_, attr)[name].abs()
        return float(series.sum() if t is None else series.iloc[t])
