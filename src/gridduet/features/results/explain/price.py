"""Say what sets a price."""

from typing import TypedDict, cast

import numpy as np
import pandas as pd

from gridduet.core import settings
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import Amount, Json, components, to_json
from gridduet.features.results import carriers
from gridduet.features.results.explain.marginal import (
    CONVERTERS,
    ONE_PORT,
    PASSIVE,
    STORAGE,
    Answer,
    Moment,
    Move,
    Wish,
)
from gridduet.features.results.explain.solution import Solution
from gridduet.features.results.explain.wording import (
    SAME,
    Finding,
    finding,
    listed,
    money,
    same,
    size,
    when,
)

SAMPLES = 24
FEWER_SAMPLES = 12
LARGE = 500
"""With more buses than this, each moment takes longer."""
MOST_SETTERS = 8

LOSSES = (
    "The run has transmission losses, which move the price from bus to bus and are not "
    "traced here."
)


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


class Price:
    """What sets the price at some buses."""

    def __init__(self, solution: Solution) -> None:
        self.solution = solution

    def _place(self, buses: pd.Index) -> str:
        if len(buses) == 1:
            return str(buses[0])
        kind = str(self.solution.n.buses.carrier[buses[0]]) or "all"
        return f"{len(buses)} {kind} buses"

    def explain(self, buses: pd.Index, t: int | None) -> Json:
        unit = f"per {self.solution.amounts[buses[0]]}"
        demand = np.zeros(len(self.solution.units.buses))
        demand[self.solution.units.buses.get_indexer(buses)] = 1 / len(buses)
        prices = self.solution.units.prices[buses].mean(axis=1)
        head = {"place": self._place(buses), "unit": unit}
        if t is not None:
            moment = self.solution.units.at(t)
            now = float(prices.iloc[t])
            return head | self._price_now(moment, demand, now)
        setters, found = self._price_over_time(demand, prices)
        mean = float(
            prices.to_numpy() @ self.solution.hours / self.solution.hours.sum()
        )
        return head | {
            "price": to_json(mean),
            "setters": setters,
            "others": 0,
            "rest": None,
            "findings": found,
        }

    def _setter(self, type_: str, name: str, **numbers: float) -> Setter:
        static = components(self.solution.n, type_).static
        carrier = str(static.at[name, "carrier"]) if "carrier" in static else ""
        found: Json = {
            "type": type_,
            "name": name,
            "label": carriers.label(self.solution.n, type_, carrier),
            "color": carriers.color(self.solution.colors, carrier),
            "change": None,
            "cost": None,
            "amount": None,
            "share": None,
        }
        found |= {key: to_json(value + 0.0) for key, value in numbers.items()}
        return cast(Setter, found)

    @property
    def _has_losses(self) -> bool:
        return settings.read(self.solution.n)["transmission_losses"]["mode"] != "off"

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
        amount = self.solution.amounts.iloc[int(np.argmax(demand))]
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
        table = self.solution.units.table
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
            limit = self.solution.limit_of(carrier) if move.type == "Generator" else []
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
            f"{self.solution.blocked(full)}."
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
        labels = [when(self.solution.n.snapshots[i]) for i in (low, high)]
        if values[high] - values[low] <= SAME:
            found.append(finding("The price is the same all the time."))
        else:
            text = (
                f"It goes from {money(values[low])} at {labels[0]} to "
                f"{money(values[high])} at {labels[1]}."
            )
            found.append(finding(text))
        order = np.argsort(values)
        count = SAMPLES if len(self.solution.units.buses) <= LARGE else FEWER_SAMPLES
        reach = np.cumsum(self.solution.hours[order]) / self.solution.hours.sum()
        count = min(count, len(values))
        at = np.unique(np.searchsorted(reach, (np.arange(count) + 0.5) / count))
        shares: dict[tuple[str, str], float] = {}
        costs: dict[tuple[str, str], list[float]] = {}
        blocked: dict[tuple[str, str], int] = {}
        unknown = 0
        asked = [int(order[min(i, len(order) - 1)]) for i in at]
        for t in asked:
            moment = self.solution.units.at(t)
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
                f"because {self.solution.blocked(often)}."
            )
            found.append(finding(text, often))
        return setters, found

    def _equals(self, ref: tuple[str, str], t: int) -> list[int]:
        """Other moments that would make up for one more MWh now at the same value."""
        power, _ = self.solution.levels(ref)
        price = self.solution.bus_price(ref)
        own = self.solution.input(ref, "marginal_cost")
        stored = self.solution.input(ref, "efficiency_store")
        given = self.solution.input(ref, "efficiency_dispatch")
        with np.errstate(divide="ignore", invalid="ignore"):
            # The cost of a storage unit is one of giving only.
            bought = price - own if ref[0] == "Store" else price
            worth = np.where(power > 0, (price - own) * given, bought / stored)
        others = {
            *self.solution.times(ref, t, 1, "empty"),
            *self.solution.times(ref, t, -1, "full"),
        }
        near = 0.02 * abs(worth[t]) + SAME
        return sorted(i for i in others if abs(worth[i] - worth[t]) <= near)

    def _stored_value(self, ref: tuple[str, str], moment: Moment) -> list[Finding]:
        power, _ = self.solution.levels(ref)
        t = moment.t
        price = self.solution.bus_price(ref)
        others = self._equals(ref, t)
        is_giving = power[t] > 0
        name = ref[1]
        own = float(self.solution.input(ref, "marginal_cost")[t])
        static = components(self.solution.n, ref[0]).static
        if not others:
            costs = f"itself costs {money(own)}" if own else "has no cost of its own"
            text = (
                f"{name} {costs}. What its energy is worth comes from other times, "
                "when it can be stored or used"
            )
            if static.at[name, f"{CATALOGUE[ref[0]].capacity}_extendable"]:
                text += ", and from what its capacity costs"
            return [finding(f"{text}.", [ref])]
        times = listed([when(self.solution.n.snapshots[i]) for i in others])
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
