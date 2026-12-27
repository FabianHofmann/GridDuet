"""Say in words what drives a result, with the components that are behind it."""

import math
from collections.abc import Iterable, Sequence
from typing import Any, Literal, TypedDict, cast

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import groups, settings
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import (
    ActionError,
    Amount,
    Json,
    bus_attributes,
    components,
    names,
    snapshot_label,
    to_json,
)
from gridduet.core.refs import Shown
from gridduet.core.selection import Selected
from gridduet.features.results import carriers, units
from gridduet.features.results.explain.marginal import (
    CONVERTERS,
    ONE_PORT,
    PASSIVE,
    STORAGE,
    Answer,
    Moment,
    Move,
    Units,
    Wish,
    tolerance,
    units_of,
)
from gridduet.features.results.facts import facts, first_port
from gridduet.features.results.statistics import main_kind
from gridduet.features.results.tables import hours_of, output

SAMPLES = 24
FEWER_SAMPLES = 12
LARGE = 500
"""With more buses than this, each moment takes longer."""
MOST_COMPONENTS = 6
MOST_SETTERS = 8
SAME = 0.005
"""Prices that differ by less count as equal."""

Topic = Literal["price", "operation", "capacity"]

LOSSES = (
    "The run has transmission losses, which move the price from bus to bus and are not "
    "traced here."
)


class Finding(TypedDict):
    text: str
    components: list[Selected]
    """Those that the text names."""


class Setter(TypedDict):
    """What would serve one more MWh, and so sets the price."""

    type: ComponentType
    name: str
    label: str
    """Its technology."""
    color: str
    change: Amount
    """How much more it would give, or less if negative. Of the whole period, None."""
    cost: Amount
    """What each of these costs."""
    amount: Amount
    """Its part of the price. All parts add up to it. Of the whole period, None."""
    share: Amount
    """Of the whole period: in which share of the time it sets the price."""


class PriceDrivers(TypedDict):
    place: str
    price: Amount
    unit: str
    setters: list[Setter]
    others: int
    """How many more units have a part in it. All of them together are `rest`."""
    rest: Amount
    findings: list[Finding]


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


def money(value: float) -> str:
    return f"{value + 0.0:,.2f}"


def when(snapshot: Any) -> str:
    """The month, day and hour, as the charts write it."""
    if isinstance(snapshot, tuple):
        return " ".join(when(level) for level in snapshot)
    if isinstance(snapshot, pd.Timestamp):
        return f"{snapshot:%m-%d %H:%M}"
    return snapshot_label(snapshot)


def size(value: float) -> str:
    digits = 0 if abs(value) >= 100 else 1 if abs(value) >= 10 else 2
    text = f"{round(value, digits) + 0.0:,.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def listed(items: Sequence[str], most: int = 3) -> str:
    shown = list(items[:most])
    if len(items) > most:
        shown.append(f"{len(items) - most} more")
    return shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"


def same(a: float, b: float) -> bool:
    return abs(a - b) <= max(SAME, 0.01 * abs(b))


def finding(text: str, refs: Iterable[tuple[str, str]] = ()) -> Finding:
    unique = dict.fromkeys(refs)
    return {"text": text, "components": [{"type": t, "name": n} for t, n in unique]}


def explain(
    n: pypsa.Network,
    colors: pypsa.Network,
    chosen: Sequence[Shown] | None,
    bus_carrier: str | None,
    index: int | None,
) -> Json:
    if index is not None and index >= len(n.snapshots):
        raise ActionError(f"There are only {len(n.snapshots)} snapshots.")
    return Explainer(n, colors).explain(chosen, bus_carrier, index)


class Explainer:
    def __init__(self, n: pypsa.Network, colors: pypsa.Network) -> None:
        self.n, self.colors = n, colors
        self.facts = facts(n)
        self.units: Units = units_of(n)
        self.hours = hours_of(n, True).to_numpy(float)
        """For prices and money. Power and energy have their own, as in PyPSA."""
        self.energy_hours = hours_of(n).to_numpy(float)
        self.has_prices = self.facts.has_prices
        self.amounts = units.of_buses(n, n.buses.index.to_series())
        self.limits = self._global_limits()

    # What it is about

    def explain(
        self, chosen: Sequence[Shown] | None, bus_carrier: str | None, t: int | None
    ) -> Json:
        refs = self._components(chosen or [])
        buses = self._buses(refs, bus_carrier, bool(chosen), t)
        about = [ref for ref in refs if ref[0] not in {"Bus", "Load", "Carrier"}]
        about.sort(key=lambda ref: -self._weight(ref, t))
        shown = [ref for ref in about if ref[0] in {*ONE_PORT, *CONVERTERS, *PASSIVE}]
        price = self._price(buses, t) if len(buses) and self.has_prices else None
        parts = []
        for ref in shown[:MOST_COMPONENTS]:
            topics: list[tuple[Topic, list[Finding]]] = [
                ("operation", self._operation(ref, t))
            ]
            if t is None:
                topics.append(("capacity", self._capacity(ref)))
            parts += [
                {"type": ref[0], "name": ref[1], "topic": topic, "findings": found}
                for topic, found in topics
                if found
            ]
        return {
            "snapshot": None if t is None else snapshot_label(self.n.snapshots[t]),
            "title": self._title(chosen, refs, buses),
            "price": price,
            "components": parts,
            "left_out": max(0, len(shown) - MOST_COMPONENTS),
            "note": ""
            if self.has_prices
            else "This run has no prices, because units are on or off, or built as a "
            "whole. So it can only say what runs, and not what it is worth.",
        }

    def _components(self, chosen: Sequence[Shown]) -> list[tuple[str, str]]:
        """Single components, in place of composites and carriers."""
        found: dict[tuple[str, str], None] = {}
        parts = groups.instances(self.n) if chosen else {}
        rows = self.facts.rows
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
                n = self.n
                buses = n.buses.index[n.buses.carrier == ref.name]
                found |= dict.fromkeys(("Bus", str(name)) for name in buses)
                own = rows[(rows.carrier == ref.name) & (rows.type != "Bus")]
                found |= dict.fromkeys(zip(own.type, own.name, strict=True))
            elif ref.name in names(self.n, ref.type):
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
        n = self.n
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
                    power, _, _ = self._series((type_, name))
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
        series = output(self.n, type_, attr)[name].abs()
        return float(series.sum() if t is None else series.iloc[t])

    # Prices

    def _place(self, buses: pd.Index) -> str:
        if len(buses) == 1:
            return str(buses[0])
        kind = str(self.n.buses.carrier[buses[0]]) or "all"
        return f"{len(buses)} {kind} buses"

    def _price(self, buses: pd.Index, t: int | None) -> Json:
        unit = f"per {self.amounts[buses[0]]}"
        demand = np.zeros(len(self.units.buses))
        demand[self.units.buses.get_indexer(buses)] = 1 / len(buses)
        prices = self.units.prices[buses].mean(axis=1)
        head = {"place": self._place(buses), "unit": unit}
        if t is not None:
            moment = self.units.at(t)
            now = float(prices.iloc[t])
            return head | self._price_now(moment, demand, now)
        setters, found = self._price_over_time(demand, prices)
        mean = float(prices.to_numpy() @ self.hours / self.hours.sum())
        return head | {
            "price": to_json(mean),
            "setters": setters,
            "others": 0,
            "rest": None,
            "findings": found,
        }

    def _setter(self, type_: str, name: str, **numbers: float) -> Setter:
        static = components(self.n, type_).static
        carrier = str(static.at[name, "carrier"]) if "carrier" in static else ""
        found: Json = {
            "type": type_,
            "name": name,
            "label": carriers.label(self.n, type_, carrier),
            "color": carriers.color(self.colors, carrier),
            "change": None,
            "cost": None,
            "amount": None,
            "share": None,
        }
        found |= {key: to_json(value + 0.0) for key, value in numbers.items()}
        return cast(Setter, found)

    @property
    def _has_losses(self) -> bool:
        return settings.read(self.n)["transmission_losses"]["mode"] != "off"

    def _price_now(self, moment: Moment, demand: np.ndarray, price: float) -> Json:
        head = {"price": to_json(price), "others": 0, "rest": None}
        answer = self._answer(moment, demand, price)
        if answer is None:
            text = "No simple reason was found. " + (
                LOSSES
                if self._has_losses
                else "The price may come from limits over time, such as ramping, or "
                "from a constraint of your own."
            )
            return head | {"setters": [], "findings": [finding(text)]}
        sign = -1.0 if answer.is_less else 1.0
        least = 0.005 * demand.max()
        moves = [move for move in answer.moves if abs(move.change) > least]
        shown, others = moves[:MOST_SETTERS], moves[MOST_SETTERS:]
        setters = [
            self._setter(
                move.type,
                move.name,
                change=sign * move.change,
                cost=move.cost,
                amount=sign * move.amount,
            )
            for move in shown
        ]
        found = [self._headline(answer, demand)]
        found += self._reasons(moment, answer)
        found += self._way(moment, demand, price, answer)
        if others:
            rest = sign * sum(move.amount for move in others)
            head |= {"others": len(others), "rest": to_json(rest)}
        return head | {"setters": setters, "findings": found}

    def _answer(
        self, moment: Moment, demand: np.ndarray, price: float
    ) -> Answer | None:
        """What sets a price, if it adds up to the price."""
        answer = moment.one_more(demand)
        if answer is None or abs(answer.cost - price) > 0.02 * abs(price) + 0.05:
            return None
        return answer

    def _headline(self, answer: Answer, demand: np.ndarray) -> Finding:
        amount = self.amounts.iloc[int(np.argmax(demand))]
        least = 0.005 * demand.max()
        sources = [m for m in answer.moves if m.type in ONE_PORT]
        ways = [m for m in answer.moves if m.type not in ONE_PORT]
        up = [m for m in sources if m.change > least]
        down = [m for m in sources if m.change < -least]
        refs = [(m.type, m.name) for m in [*up[:3], *down[:3]]]
        if answer.is_less:
            fewer = [m.name for m in down] or [m.name for m in ways if m.change < 0]
            text = f"Nothing can give more here. One {amount} less would save this "
            text += "price"
            if fewer:
                text += f": {listed(fewer)} would run less"
                more = [m.name for m in up]
                text += f", and {listed(more)} more" if more else ""
            return finding(f"{text}.", refs)
        if not sources:
            if not ways:
                return finding(f"One more {amount} here would cost nothing.")
            who = listed([m.name for m in ways])
            text = f"One more {amount} here would come from what {who} takes now."
            return finding(text, [(m.type, m.name) for m in ways[:3]])
        if len(up) == 1 and not down:
            one = up[0]
            if same(one.amount, answer.cost):
                if abs(one.change - 1) <= 0.005:
                    text = f"One more {amount} here would come from {one.name}, so it "
                    text += f"sets the price, with {money(one.cost)} for each."
                else:
                    text = f"One more {amount} here would take {size(one.change)} from "
                    text += f"{one.name}, for {money(one.cost)} each. So it sets the "
                    text += "price."
                return finding(text, refs)
            costly = [m for m in ways if abs(m.amount) > SAME][:3]
            text = f"One more {amount} here would take {size(one.change)} from "
            text += f"{one.name}, for {money(one.cost)} each, by way of "
            text += listed([m.name for m in costly]) + ". Their costs add up to the "
            text += "price."
            return finding(text, [*refs, *((m.type, m.name) for m in costly)])
        gives = listed([f"{size(m.change)} from {m.name}" for m in up]) if up else ""
        text = f"One more {amount} here would take {gives}"
        if down:
            less = listed([f"{size(-m.change)} at {m.name}" for m in down])
            if up:
                text += f", while {less} would have to go down"
            else:
                text = f"One more {amount} here would come from {less}, which uses less"
        text += ". Their costs add up to the price."
        return finding(text, refs)

    def _reasons(self, moment: Moment, answer: Answer) -> list[Finding]:
        """Why these units cost what they do, if it is not only their own cost."""
        found = []
        table = self.units.table
        for move in answer.moves[:3]:
            at = np.flatnonzero(
                (table.type == move.type) & (table["name"] == move.name)
            )
            if move.type in PASSIVE or not len(at):
                if move.type in PASSIVE:
                    text = (
                        f"{move.name} is full, and one more MW of it would cost "
                        f"{money(move.cost)} for this hour."
                    )
                    found.append(finding(text, [(move.type, move.name)]))
                continue
            i, ref = int(at[0]), (move.type, move.name)
            if move.type in STORAGE:
                found += self._stored_value(ref, moment)
                continue
            own, extra = moment.cost[i], move.cost - moment.cost[i]
            if abs(extra) <= SAME * max(1.0, abs(move.cost)):
                continue
            if move.type in CONVERTERS and abs(move.amount) < SAME:
                continue
            carrier = str(table.carrier.iloc[i])
            limit = self._limit_of(carrier) if move.type == "Generator" else []
            if table.extendable.iloc[i] and not moment.can_rise[i] and move.change > 0:
                text = (
                    f"{move.name} runs at all of its capacity. Its own cost is "
                    f"{money(own)}. The other {money(extra)} pay for building it, "
                    "because more demand now needs more capacity."
                )
                found.append(finding(text, [ref]))
            elif limit:
                text = (
                    f"{move.name} itself costs {money(own)}. The limit "
                    f"{listed(limit)} adds {money(extra)}."
                )
                found.append(
                    finding(text, [ref, *(("GlobalConstraint", g) for g in limit)])
                )
            else:
                text = (
                    f"{move.name} itself costs {money(own)}. Other limits, such as "
                    f"ramping or a custom constraint, add {money(extra)}."
                )
                found.append(finding(text, [ref]))
        return found

    def _blocked(self, full: list[tuple[str, str]]) -> str:
        """That lines and links are full, or not there at all."""
        built = [self._built(ref) > tolerance(0.0) for ref in full]
        parts = []
        for is_built, state in ((True, "full"), (False, "not built")):
            some = [
                name for (_, name), b in zip(full, built, strict=True) if b == is_built
            ]
            if some:
                parts.append(
                    f"{listed(some)} {'is' if len(some) == 1 else 'are'} {state}"
                )
        return " and ".join(parts)

    def _built(self, ref: tuple[str, str]) -> float:
        return float(components(self.n, ref[0]).static.at[ref[1], self._size(ref)])

    def _way(
        self, moment: Moment, demand: np.ndarray, price: float, answer: Answer
    ) -> list[Finding]:
        """What keeps cheaper power away."""
        wish = self._wish(moment, demand, price, answer)
        if wish is None:
            return []
        sources = self._sources(wish)
        full = wish.full[:3]
        who = listed([m.name for m in sources], 2) if sources else "elsewhere"
        text = (
            f"Cheaper supply from {who}, for {money(wish.cost)}, cannot get here: "
            f"{self._blocked(full)}."
        )
        return [finding(text, [*full, *((m.type, m.name) for m in sources[:2])])]

    def _sources(self, wish: Wish) -> list[Move]:
        sources = [m for m in wish.moves if m.type in ONE_PORT and m.change > 0]
        return sources or [m for m in wish.moves if m.change < 0]

    def _wish(
        self, moment: Moment, demand: np.ndarray, price: float, answer: Answer
    ) -> Wish | None:
        """Cheaper power that does not get here, because something is full."""
        wish = moment.without_limits(demand)
        if wish is None or not wish.full:
            return None
        if wish.cost > price - max(SAME, 0.01 * abs(price)):
            return None
        # It may already come from there, over a line that would have to grow.
        used = {(m.type, m.name) for m in answer.moves if m.type in ONE_PORT}
        is_same = {(m.type, m.name) for m in self._sources(wish)} == used
        return None if is_same else wish

    def _price_over_time(
        self, demand: np.ndarray, prices: pd.Series
    ) -> tuple[list[Setter], list[Finding]]:
        """Ask at some moments, spread evenly from the lowest to the highest price."""
        values = prices.to_numpy(float)
        found = []
        low, high = int(np.nanargmin(values)), int(np.nanargmax(values))
        labels = [when(self.n.snapshots[i]) for i in (low, high)]
        if values[high] - values[low] <= SAME:
            found.append(finding("The price is the same all the time."))
        else:
            text = (
                f"It goes from {money(values[low])} at {labels[0]} to "
                f"{money(values[high])} at {labels[1]}."
            )
            found.append(finding(text))
        order = np.argsort(values)
        count = SAMPLES if len(self.units.buses) <= LARGE else FEWER_SAMPLES
        reach = np.cumsum(self.hours[order]) / self.hours.sum()
        count = min(count, len(values))
        at = np.unique(np.searchsorted(reach, (np.arange(count) + 0.5) / count))
        shares: dict[tuple[str, str], float] = {}
        costs: dict[tuple[str, str], list[float]] = {}
        blocked: dict[tuple[str, str], int] = {}
        unknown = 0
        asked = [int(order[min(i, len(order) - 1)]) for i in at]
        for t in asked:
            moment = self.units.at(t)
            answer = self._answer(moment, demand, float(values[t]))
            if answer is None or not answer.moves:
                unknown += answer is None
                continue
            sources = [m for m in answer.moves if m.type in ONE_PORT] or answer.moves
            total = sum(abs(m.change) for m in sources)
            for m in sources:
                key = (m.type, m.name)
                shares[key] = shares.get(key, 0.0) + abs(m.change) / total
                costs.setdefault(key, []).append(m.cost)
            wish = self._wish(moment, demand, float(values[t]), answer)
            if wish:
                for ref in wish.full:
                    blocked[ref] = blocked.get(ref, 0) + 1
        ranked = sorted(shares.items(), key=lambda item: -item[1])
        setters = [
            self._setter(
                *key, share=share / len(asked), cost=float(np.mean(costs[key]))
            )
            for key, share in ranked[:MOST_SETTERS]
            if share / len(asked) > 0.01
        ]
        if setters:
            first = setters[0]
            share = 100 * ranked[0][1] / len(asked)
            text = f"{first['name']} sets it most often, in about {share:.0f} % of the "
            text += "time."
            if len(asked) < len(values):
                text += f" This looks at {len(asked)} of {len(values):,} moments."
            found.append(finding(text, [(first["type"], first["name"])]))
        if unknown:
            share = 100 * unknown / len(asked)
            text = (
                f"In about {share:.0f} % of the time, no simple reason was found. "
                + (
                    LOSSES
                    if self._has_losses
                    else "The price may then come from limits over time or a "
                    "constraint of your own."
                )
            )
            found.append(finding(text))
        if blocked:
            often = sorted(blocked, key=lambda ref: -blocked[ref])[:3]
            share = 100 * max(blocked.values()) / len(asked)
            text = (
                f"In up to {share:.0f} % of the time, cheaper supply cannot get here, "
                f"because {self._blocked(often)}."
            )
            found.append(finding(text, often))
        return setters, found

    # Limits on emissions or the energy of a carrier

    def _global_limits(self) -> list[tuple[str, set[str]]]:
        """The binding ones, and the carriers that they are about."""
        n, found = self.n, []
        for name, row in components(n, "GlobalConstraint").static.iterrows():
            if not row.get("mu") or pd.isna(row.mu):
                continue
            attribute = str(row.carrier_attribute)
            if row.type == "primary_energy" and attribute in n.carriers:
                weights = n.carriers[attribute].fillna(0)
                found.append((str(name), set(weights.index[weights != 0])))
            elif row.type == "operational_limit":
                found.append((str(name), {attribute}))
        return found

    def _limit_of(self, carrier: str) -> list[str]:
        return [name for name, among in self.limits if carrier in among]

    # Storage

    def _levels(self, ref: tuple[str, str]) -> tuple[np.ndarray, np.ndarray]:
        type_, name = ref
        attr = "e" if type_ == "Store" else "state_of_charge"
        power = output(self.n, type_, "p")[name].to_numpy(float)
        return power, output(self.n, type_, attr)[name].to_numpy(float)

    def _input(self, ref: tuple[str, str], attr: str) -> np.ndarray:
        """An input over all of the time."""
        type_, name = ref
        c = components(self.n, type_)
        if attr in c.dynamic and name in c.dynamic[attr]:
            return c.dynamic[attr][name].to_numpy(float)
        return np.full(len(self.n.snapshots), float(c.static.at[name, attr]))

    def _bus_price(self, ref: tuple[str, str]) -> np.ndarray:
        bus = components(self.n, ref[0]).static.at[ref[1], "bus"]
        return self.units.prices[bus].to_numpy(float)

    def _times(self, ref: tuple[str, str], t: int, step: int, gate: str) -> list[int]:
        """Moments before (-1) or after (1) that do the opposite with the energy.

        Until the storage is empty or full in between, as `gate` says: energy cannot be
        kept over an empty moment, and no more of it over a full one.
        """
        static = components(self.n, ref[0]).static
        power, level = self._levels(ref)
        most = float(static.at[ref[1], self._size(ref)])
        if ref[0] == "StorageUnit":
            most *= float(static.at[ref[1], "max_hours"])
        near = tolerance(most)
        closed = level <= near if gate == "empty" else level >= most - near
        still = tolerance(np.abs(power).max())
        cyclic = "e_cyclic" if ref[0] == "Store" else "cyclic_state_of_charge"
        is_cyclic = bool(static.at[ref[1], cyclic])
        count, found, i = len(power), [], t
        for _ in range(count - 1):
            # The level is that at the end of a snapshot.
            if closed[(i if step == 1 else i - 1) % count]:
                break
            i += step
            if not 0 <= i < count and not is_cyclic:
                break
            i %= count
            if abs(power[i]) > still and (power[i] > 0) != (power[t] > 0):
                found.append(i)
        return sorted(found)

    def _equals(self, ref: tuple[str, str], t: int) -> list[int]:
        """Other moments that would make up for one more MWh now at the same value."""
        power, _ = self._levels(ref)
        price = self._bus_price(ref)
        own = self._input(ref, "marginal_cost")
        stored = self._input(ref, "efficiency_store")
        given = self._input(ref, "efficiency_dispatch")
        with np.errstate(divide="ignore", invalid="ignore"):
            # The cost of a storage unit is one of giving only.
            bought = price - own if ref[0] == "Store" else price
            worth = np.where(power > 0, (price - own) * given, bought / stored)
        others = {*self._times(ref, t, 1, "empty"), *self._times(ref, t, -1, "full")}
        near = 0.02 * abs(worth[t]) + SAME
        return sorted(i for i in others if abs(worth[i] - worth[t]) <= near)

    def _size(self, ref: tuple[str, str]) -> str:
        return f"{CATALOGUE[ref[0]].capacity}_opt"

    def _stored_value(self, ref: tuple[str, str], moment: Moment) -> list[Finding]:
        power, _ = self._levels(ref)
        t = moment.t
        price = self._bus_price(ref)
        others = self._equals(ref, t)
        is_giving = power[t] > 0
        name = ref[1]
        own = float(self._input(ref, "marginal_cost")[t])
        static = components(self.n, ref[0]).static
        if not others:
            costs = f"itself costs {money(own)}" if own else "has no cost of its own"
            text = (
                f"{name} {costs}. What its energy is worth comes from other times, "
                "when it can be stored or used"
            )
            if static.at[name, f"{CATALOGUE[ref[0]].capacity}_extendable"]:
                text += ", and from what its capacity costs"
            return [finding(f"{text}.", [ref])]
        times = listed([when(self.n.snapshots[i]) for i in others])
        mean = float(np.mean(price[others]))
        if is_giving:
            text = (
                f"{name} has no fuel. To give more now, it has to store more or give "
                f"less at another time, such as {times}, at {money(mean)}. With its "
                f"losses{f' and its own cost of {money(own)}' if own else ''}, that "
                f"makes {money(price[t])} now."
            )
        else:
            text = (
                f"{name} is charging. If it stores less now, it can give less at "
                f"another time, such as {times}, where that is worth {money(mean)}. "
                f"With its losses, that makes {money(price[t])} now."
            )
        return [finding(text, [ref])]

    # What a component does

    def _operation(self, ref: tuple[str, str], t: int | None) -> list[Finding]:
        type_ = ref[0]
        if type_ in PASSIVE:
            return self._line(ref, t)
        if type_ in STORAGE:
            return self._storage(ref, t)
        return self._unit(ref, t)

    def _rate(self, ref: tuple[str, str]) -> str:
        """The unit of its power, such as MW."""
        static = components(self.n, ref[0]).static
        bus = static.at[ref[1], "bus" if "bus" in static else "bus0"]
        return units.rate(str(self.amounts.get(bus, units.ENERGY)))

    def _position(self, ref: tuple[str, str]) -> int:
        table = self.units.table
        found = np.flatnonzero((table.type == ref[0]) & (table["name"] == ref[1]))
        return int(found[0]) if len(found) else -1

    def _ends(self, ref: tuple[str, str], is_reversed: bool) -> str:
        """Where a converter takes and gives, for a sentence."""
        static = components(self.n, ref[0]).static
        ends = [static.at[ref[1], bus] for bus in ("bus0", "bus1")]
        return "from {} to {}".format(*(reversed(ends) if is_reversed else ends))

    def _missing(self, ref: tuple[str, str]) -> Finding:
        name = ref[1]
        if components(self.n, ref[0]).static.active[name]:
            text = f"What {name} gives arrives at another time. That is not explained "
            return finding(f"{text}here.", [ref])
        return finding(f"{name} is not active in this period.", [ref])

    def _unit(self, ref: tuple[str, str], t: int | None) -> list[Finding]:
        at = self._position(ref)
        type_, name = ref
        if at < 0:
            return [self._missing(ref)]
        if t is None:
            return self._unit_over_time(ref)
        moment, rate = self.units.at(t), self._rate(ref)
        power, high, low = moment.power[at], moment.high[at], moment.low[at]
        capacity = float(self.units.table.capacity.iloc[at])
        worth, cost, near = moment.worth[at], moment.cost[at], moment.near[at]
        if capacity <= tolerance(0.0):
            return [finding(f"{name} has no capacity.", [ref])]
        is_generator = type_ == "Generator"
        # It uses energy: a link in reverse, or a generator that is a consumer.
        is_reversed = power < -near
        does = "takes" if is_reversed and is_generator else "runs"
        does += " in reverse" if is_reversed and not is_generator else ""
        if not self.has_prices:
            text = f"{name} {does} at {size(abs(power))} of {size(capacity)} {rate}."
            return [finding(text.replace("takes at", "takes"), [ref])]
        if is_generator:
            bus = str(components(self.n, type_).static.at[name, "bus"])
            value = f"the price here is {money(self.units.prices[bus].iloc[moment.t])}"
        else:
            way = -1 if is_reversed else 1
            value = f"one MWh earns {money(way * worth)} {self._ends(ref, is_reversed)}"
        costs = f"it costs {money(cost)}"
        if is_reversed:
            costs = (
                f"one MWh is worth {money(cost)} to it"
                if is_generator
                else f"it costs {money(-cost)}"
            )
        if moment.is_given[at]:
            text = (
                f"{name} {does} at {size(abs(power))} {rate}, as its input p_set says"
            )
            text = f"{text.replace('takes at', 'takes')}: {value} and {costs}."
            return [finding(text, [ref])]
        if high <= near and low >= -near:
            text = f"{name} is not available at this time, whatever the price."
            return [finding(text, [ref])]
        if power >= high - near and not is_reversed and high > near:
            limited = high < capacity - near
            why = f" of {size(capacity)}, because no more is available"
            text = (
                f"{name} gives all it can, {size(power)} {rate}"
                f"{why if limited else ''}: {value} and {costs}."
            )
            return [finding(text, [ref]), *self._profit(at, moment.rent[at])]
        if power <= low + near and is_reversed:
            all_ = (
                "takes all it can" if is_generator else "runs in reverse at its limit"
            )
            text = f"{name} {all_}, {size(-power)} {rate}: {value} and {costs}."
            return [finding(text, [ref]), *self._profit(at, -moment.rent[at])]
        limit = self._limit_of(str(self.units.table.carrier.iloc[at]))
        limit = limit if is_generator else []
        because = (
            f"The limit {listed(limit)} keeps it from running more."
            if limit
            else "Another limit must hold it back, such as ramping or a constraint of "
            "your own."
        )
        refs = [ref, *(("GlobalConstraint", g) for g in limit)]
        is_least = power <= low + near or (abs(power) <= near and low >= -near)
        if is_least or abs(power) <= near:
            state = "stands still" if abs(power) <= near else "runs as low as it may"
            if moment.is_held[at] and worth > cost:
                text = f"{name} {state}, although {costs} and {value}. {because}"
                found = [finding(text, refs)]
            else:
                text = f"{name} {state}, because {costs} and {value}."
                found = [finding(text, [ref])]
        else:
            most = size(-low if is_reversed else high)
            text = f"{name} {does} at {size(abs(power))} of {most} {rate}"
            text = text.replace("takes at", "takes")
            if not moment.is_held[at]:
                text += (
                    f". It is one of those that balance the network now, so {value}, "
                    "just what it costs."
                    if not is_reversed
                    else f". It is one of those that balance the network now: {value} "
                    f"and {costs}."
                )
                found = [finding(text, [ref])]
            elif limit:
                extra = money(worth - cost)
                text += (
                    f": {value} and {costs}. The limit {listed(limit)} makes up for "
                    f"the other {extra}."
                )
                found = [finding(text, refs)]
            else:
                text += (
                    f": {value} and {costs}. Another limit must keep it there, such as "
                    "ramping or a constraint of your own."
                )
                found = [finding(text, [ref])]
        varies = is_generator and name in components(self.n, type_).dynamic["p_max_pu"]
        if varies and high - power > near:
            found += self._curtailed(ref, moment, high - power, rate)
        return found

    def _profit(self, at: int, rent: float) -> list[Finding]:
        if rent <= SAME:
            return []
        is_built = self.units.table.extendable.iloc[at]
        use = "helps to pay for its capacity" if is_built else "is its profit"
        limit = self._limit_of(str(self.units.table.carrier.iloc[at]))
        if self.units.table.type.iloc[at] == "Generator" and limit:
            use = f"also pays for the limit {listed(limit)}"
        return [finding(f"The difference, {money(rent)} per MWh, {use}.")]

    def _curtailed(
        self, ref: tuple[str, str], moment: Moment, unused: float, rate: str
    ) -> list[Finding]:
        """Why available wind or sun is not used."""
        bus = components(self.n, ref[0]).static.at[ref[1], "bus"]
        supply = np.zeros(len(self.units.buses))
        supply[self.units.buses.get_loc(bus)] = 1.0
        text = (
            f"{size(unused)} {rate} more would be available, but nobody here needs it"
        )
        wish = moment.without_limits(supply, is_supply=True)
        cost = moment.cost[self._position(ref)]
        if wish is None or not wish.full or wish.cost <= cost + SAME:
            return [finding(f"{text} at this price.", [ref])]
        full = wish.full[:3]
        others = [m for m in wish.moves if m.type in ONE_PORT and m.change < 0][:2]
        text += (
            f". Elsewhere it could replace {listed([m.name for m in others])}, for "
            f"{money(wish.cost)}, but {self._blocked(full)}."
            if others
            else f", and {self._blocked(full)}."
        )
        return [finding(text, [*full, *((m.type, m.name) for m in others)])]

    def _series(
        self, ref: tuple[str, str]
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The power of a unit, and the most and the least that it can give."""
        type_, name = ref
        c = components(self.n, type_)
        attr = "p" if type_ != "Link" or not c.dynamic["p"].empty else "p0"
        capacity = float(c.static.at[name, self._size(ref)])
        power = output(self.n, type_, attr)[name].to_numpy(float)
        high = self._input(ref, "p_max_pu") * capacity
        return power, high, self._input(ref, "p_min_pu") * capacity

    def _unit_over_time(self, ref: tuple[str, str]) -> list[Finding]:
        type_, name = ref
        power, high, low = self._series(ref)
        capacity = self._built(ref)
        hours = self.energy_hours
        near, total = tolerance(capacity), hours.sum()
        if capacity <= near:
            return []
        share = lambda mask: 100 * hours[mask].sum() / total  # noqa: E731
        is_most = (high > near) & (power >= high - near)
        full = share(is_most | ((low < -near) & (power <= low + near)))
        still = share(np.abs(power) <= near)
        use = 100 * (np.abs(power) @ hours) / total / capacity
        text = (
            f"{name} uses {use:.0f} % of its capacity on average. It runs at its limit "
            f"in {full:.0f} % of the time and stands still in {still:.0f} %."
        )
        found = [finding(text, [ref])]
        varies = (
            type_ == "Generator"
            and name in components(self.n, type_).dynamic["p_max_pu"]
        )
        unused = np.clip(high - power, 0, None)
        if varies and (unused > near).any():
            lost, possible = unused @ hours, high @ hours
            worst = int(np.argmax(unused))
            amount = self.amounts.get(
                components(self.n, type_).static.at[name, "bus"], units.ENERGY
            )
            text = (
                f"{size(lost)} {amount} are not used, {100 * lost / possible:.1f} % of "
                f"what was available. The most at {when(self.n.snapshots[worst])}."
            )
            found.append(finding(text, [ref]))
            if self.has_prices:
                rate = self._rate(ref)
                found += self._curtailed(
                    ref, self.units.at(worst), float(unused[worst]), rate
                )
                found[-1]["text"] = f"At that time: {found[-1]['text']}"
        return found

    def _storage(self, ref: tuple[str, str], t: int | None) -> list[Finding]:
        _, name = ref
        if self._position(ref) < 0:
            return [self._missing(ref)]
        power, level = self._levels(ref)
        rate, most = self._rate(ref), float(np.abs(power).max())
        amount = rate + "h" if not rate.endswith("/h") else rate.removesuffix("/h")
        price = self._bus_price(ref)
        near = tolerance(most)
        gives, takes = power > near, power < -near
        if not gives.any() and not takes.any():
            return [finding(f"{name} is not used at all.", [ref])]
        if t is None:
            hours = self.energy_hours
            energy = float((power * hours)[gives].sum())
            text = f"{name} gives {size(energy)} {amount} in all"
            if self.has_prices and gives.any() and takes.any():
                sold = np.average(price[gives], weights=(power * hours)[gives])
                bought = np.average(price[takes], weights=-(power * hours)[takes])
                text += (
                    f". It stores when the price is {money(bought)} on average, and "
                    f"gives at {money(sold)}"
                )
            return [finding(f"{text}.", [ref])]
        if not self.has_prices:
            text = f"{name} holds {size(level[t])} {amount}."
            return [finding(text, [ref])]
        if not gives[t] and not takes[t]:
            text = (
                f"{name} waits, with {size(level[t])} {amount} stored. At a price of "
                f"{money(price[t])}, it is better to store or give at another time."
            )
            return [finding(text, [ref])]
        does = "gives" if gives[t] else "stores"
        text = (
            f"{name} {does} {size(abs(power[t]))} {rate} at a price of "
            f"{money(price[t])}, and holds {size(level[t])} {amount} after that."
        )
        found = [finding(text, [ref])]
        others = self._times(ref, t, -1 if gives[t] else 1, "empty")
        if others:
            times = listed([when(self.n.snapshots[i]) for i in others])
            mean = float(np.mean(price[others]))
            text = (
                f"It has stored this energy at {times}, when the price was "
                f"{money(mean)}."
                if gives[t]
                else f"It gives this energy back at {times}, when the price is "
                f"{money(mean)}."
            )
            found.append(finding(text))
        return found

    def _line(self, ref: tuple[str, str], t: int | None) -> list[Finding]:
        type_, name = ref
        static = components(self.n, type_).static
        flow = output(self.n, type_, "p0")[name].to_numpy(float)
        limit = self._input(ref, "s_max_pu") * float(static.at[name, "s_nom_opt"])
        bus0, bus1 = str(static.at[name, "bus0"]), str(static.at[name, "bus1"])
        full = np.abs(flow) >= limit - tolerance(limit)
        rate, hours = self._rate(ref), self.energy_hours
        prices = self.units.prices
        gap = (prices[bus1] - prices[bus0]).to_numpy(float)
        if t is None and limit.max() <= tolerance(0.0):
            return [finding(f"{name} has no capacity.", [ref])]
        if t is None:
            share = 100 * hours[full].sum() / hours.sum()
            use = 100 * np.nanmax(np.abs(flow) / np.where(limit > 0, limit, np.nan))
            text = (
                f"{name} is full in {share:.0f} % of the time."
                if full.any()
                else f"{name} is never full. At most, it uses {use:.0f} %."
            )
            found = [finding(text, [ref])]
            if self.has_prices:
                mean = float(np.abs(gap) @ self.hours / self.hours.sum())
                if mean > SAME:
                    text = (
                        f"The prices in {bus0} and {bus1} differ by {money(mean)} on "
                        "average."
                    )
                    found.append(finding(text, [("Bus", bus0), ("Bus", bus1)]))
            return found
        if limit[t] <= tolerance(0.0):
            text = f"{name} has no capacity, so nothing goes over it."
            return [finding(text, [ref, ("Bus", bus0), ("Bus", bus1)])]
        start, end = (bus0, bus1) if flow[t] >= 0 else (bus1, bus0)
        text = (
            f"{size(abs(flow[t]))} of {size(limit[t])} {rate} go from {start} to {end}"
            f"{', so it is full' if full[t] else ''}."
        )
        found = [finding(text, [ref, ("Bus", start), ("Bus", end)])]
        if not self.has_prices:
            return found
        toll = 0.0
        if full[t]:
            moment = self.units.at(t)
            lines = moment.lines
            at = np.flatnonzero((lines.type == type_) & (lines["name"] == name))
            ways = lines.full.to_numpy()[at]
            toll = float(moment.toll(at, ways)[0]) if len(at) else 0.0
        if toll > SAME:
            text = (
                f"One more MW of capacity would save {money(toll)} for this hour, "
                "because cheaper supply could replace more expensive one."
            )
            found.append(finding(text))
        here = float(prices[start].iloc[t])
        there = float(prices[end].iloc[t])
        if abs(there - here) <= SAME:
            text = f"The price is the same at both ends, {money(here)}."
        elif full[t]:
            text = f"The price is {money(here)} in {start} and {money(there)} in {end}."
        else:
            text = (
                f"The price is {money(here)} in {start} and {money(there)} in {end}, "
                "although this line has room. Power splits over all lines of a mesh, "
                "so another full line keeps it from being used."
            )
        found.append(finding(text, [("Bus", start), ("Bus", end)]))
        return found

    # Why something was built

    def _capacity(self, ref: tuple[str, str]) -> list[Finding]:
        type_, name = ref
        static = components(self.n, type_).static
        size_ = str(CATALOGUE[type_].capacity)
        built = float(static.at[name, f"{size_}_opt"])
        unit = self._rate(ref)
        if type_ == "Store":
            unit = unit + "h" if not unit.endswith("/h") else unit.removesuffix("/h")
        if not bool(static.at[name, f"{size_}_extendable"]):
            text = (
                f"Its capacity of {size(built)} {unit} is given, and not a choice of "
                "the optimization."
            )
            return [finding(text, [ref])]
        near = tolerance(built)
        low = float(static.at[name, f"{size_}_min"])
        high = float(static.at[name, f"{size_}_max"])
        cost = self._once(self.facts.capital_cost, ref) + self._once(
            self.facts.fixed_cost, ref
        )
        if built <= near:
            return [finding(self._not_built(ref), [ref])]
        where = ""
        if math.isfinite(high) and built >= high - tolerance(high):
            where = ", the most that is allowed. More would pay off"
        elif low > 0 and built <= low + tolerance(low):
            where = ", the least that is allowed. Less would do"
        found = [finding(f"{size(built)} {unit} are built{where}.", [ref])]
        if not self.has_prices or type_ in PASSIVE:
            return found
        ports = self.facts.rows.loc[[type_]]
        ports = ports[ports.index.get_level_values(1) == name]
        earned = float(self.facts.revenue.reindex(ports.index).sum())
        spent = self._once(self.facts.operating_cost, ref)
        text = f"It earns {size(earned - spent)} above its operating cost"
        limit = self._limit_of(str(static.at[name, "carrier"]))
        if not where and cost and abs(earned - spent - cost) <= 0.02 * cost:
            text += (
                f", which just pays for its capacity of {size(cost)}. The optimization "
                "builds until one more would not pay any more."
            )
        elif not where and limit and type_ == "Generator":
            text += (
                f", and its capacity costs {size(cost)}. The rest pays for the limit "
                f"{listed(limit)}."
            )
        else:
            text += f", and its capacity costs {size(cost)}."
        found.append(finding(text, [ref]))
        found += self._best_times(ref, earned - spent)
        return found

    def _once(self, values: pd.Series, ref: tuple[str, str]) -> float:
        key = (*ref, first_port(self.n, ref[0]))
        value = float(values.get(key, 0.0))
        return 0.0 if math.isnan(value) else value

    def _rent_over_time(self, ref: tuple[str, str]) -> np.ndarray | None:
        """What one more MWh of a unit would earn above its cost, at each moment."""
        type_, name = ref
        if type_ == "Generator":
            earned = self._bus_price(ref) * self._input(ref, "sign")
        elif type_ in CONVERTERS:
            static = components(self.n, type_).static
            earned = np.zeros(len(self.hours))
            for attr in bus_attributes(self.n, type_):
                bus, port = static.at[name, attr], attr[3:]
                if not bus:
                    continue
                if type_ == "Process":
                    gives = self._input(ref, f"rate{port}")
                elif port == "0":
                    gives = np.full(len(self.hours), -1.0)
                else:
                    gives = self._input(ref, f"efficiency{'' if port == '1' else port}")
                earned = earned + gives * self.units.prices[bus].to_numpy(float)
        else:
            return None
        return np.asarray(earned - self._input(ref, "marginal_cost"))

    def _not_built(self, ref: tuple[str, str]) -> str:
        type_, name = ref
        rent = self._rent_over_time(ref) if self.has_prices else None
        if rent is None:
            return f"Nothing is built of {name}: it would not pay off."
        available = self._input(ref, "p_max_pu")
        gain = float(np.clip(rent, 0, None) * available @ self.hours)
        cost = float(components(self.n, type_).static.at[name, "capital_cost"])
        static = components(self.n, type_).static
        most = float(static.at[name, f"{CATALOGUE[type_].capacity}_max"])
        if most <= tolerance(0.0):
            return f"Nothing is built of {name}, because the most allowed is 0."
        if gain > 1.01 * cost + SAME:
            limit = self._limit_of(
                str(components(self.n, type_).static.at[name, "carrier"])
            )
            why = (
                f"the limit {listed(limit)} keeps it out"
                if limit and type_ == "Generator"
                else "something else keeps it out, such as a limit or another period"
            )
            return (
                f"Nothing is built of {name}. 1 {self._rate(ref)} would cost "
                f"{size(cost)} and earn {size(gain)} above its operating cost, but "
                f"{why}."
            )
        return (
            f"Nothing is built of {name}: 1 {self._rate(ref)} would cost {size(cost)}, "
            f"but earn only {size(gain)} above its operating cost."
        )

    def _best_times(self, ref: tuple[str, str], total: float) -> list[Finding]:
        """Say if a few moments pay for the capacity."""
        rent = self._rent_over_time(ref)
        if rent is None or total <= 0:
            return []
        power, _, _ = self._series(ref)
        earned = np.clip(rent * power, 0, None) * self.hours
        if earned.sum() <= 0:
            return []
        order = np.argsort(-earned)
        needed = int(np.searchsorted(np.cumsum(earned[order]), 0.8 * earned.sum())) + 1
        share = 100 * self.hours[order[:needed]].sum() / self.hours.sum()
        best = when(self.n.snapshots[int(order[0])])
        text = (
            f"80 % of that comes from {share:.0f} % of the time. The best moment is "
            f"{best}."
        )
        return [finding(text)]
