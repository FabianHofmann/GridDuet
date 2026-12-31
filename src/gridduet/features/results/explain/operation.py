"""Say why a component runs as it does."""

import numpy as np

from gridduet.core.grid import components
from gridduet.features.results import units
from gridduet.features.results.explain.marginal import (
    ONE_PORT,
    PASSIVE,
    STORAGE,
    Moment,
    tolerance,
)
from gridduet.features.results.explain.solution import Solution
from gridduet.features.results.explain.wording import (
    SAME,
    Finding,
    finding,
    listed,
    money,
    size,
    when,
)
from gridduet.features.results.tables import output


class Operation:
    """Why a component runs as it does."""

    def __init__(self, solution: Solution) -> None:
        self.solution = solution

    def explain(self, ref: tuple[str, str], t: int | None) -> list[Finding]:
        type_ = ref[0]
        if type_ in PASSIVE:
            return self._line(ref, t)
        if type_ in STORAGE:
            return self._storage(ref, t)
        return self._unit(ref, t)

    def _position(self, ref: tuple[str, str]) -> int:
        table = self.solution.units.table
        found = np.flatnonzero((table.type == ref[0]) & (table["name"] == ref[1]))
        return int(found[0]) if len(found) else -1

    def _ends(self, ref: tuple[str, str], is_reversed: bool) -> str:
        """Where a converter takes and gives, for a sentence."""
        static = components(self.solution.n, ref[0]).static
        ends = [static.at[ref[1], bus] for bus in ("bus0", "bus1")]
        return "from {} to {}".format(*(reversed(ends) if is_reversed else ends))

    def _missing(self, ref: tuple[str, str]) -> Finding:
        name = ref[1]
        if components(self.solution.n, ref[0]).static.active[name]:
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
        moment, rate = self.solution.units.at(t), self.solution.rate(ref)
        power, high, low = moment.power[at], moment.high[at], moment.low[at]
        capacity = float(self.solution.units.table.capacity.iloc[at])
        worth, cost, near = moment.worth[at], moment.cost[at], moment.near[at]
        if capacity <= tolerance(0.0):
            return [finding(f"{name} has no capacity.", [ref])]
        is_generator = type_ == "Generator"
        # It uses energy: a link in reverse, or a generator that is a consumer.
        is_reversed = power < -near
        does = "takes" if is_reversed and is_generator else "runs"
        does += " in reverse" if is_reversed and not is_generator else ""
        if not self.solution.has_prices:
            text = f"{name} {does} at {size(abs(power))} of {size(capacity)} {rate}."
            return [finding(text.replace("takes at", "takes"), [ref])]
        if is_generator:
            bus = str(components(self.solution.n, type_).static.at[name, "bus"])
            here = self.solution.units.prices[bus].iloc[moment.t]
            value = f"the price here is {money(here)}"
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
        limit = self.solution.limit_of(str(self.solution.units.table.carrier.iloc[at]))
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
        varies = (
            is_generator
            and name in components(self.solution.n, type_).dynamic["p_max_pu"]
        )
        if varies and high - power > near:
            found += self._curtailed(ref, moment, high - power, rate)
        return found

    def _profit(self, at: int, rent: float) -> list[Finding]:
        if rent <= SAME:
            return []
        is_built = self.solution.units.table.extendable.iloc[at]
        use = "helps to pay for its capacity" if is_built else "is its profit"
        limit = self.solution.limit_of(str(self.solution.units.table.carrier.iloc[at]))
        if self.solution.units.table.type.iloc[at] == "Generator" and limit:
            use = f"also pays for the limit {listed(limit)}"
        return [finding(f"The difference, {money(rent)} per MWh, {use}.")]

    def _curtailed(
        self, ref: tuple[str, str], moment: Moment, unused: float, rate: str
    ) -> list[Finding]:
        """Why available wind or sun is not used."""
        bus = components(self.solution.n, ref[0]).static.at[ref[1], "bus"]
        supply = np.zeros(len(self.solution.units.buses))
        supply[self.solution.units.buses.get_loc(bus)] = 1.0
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
            f"{money(wish.cost)}, but {self.solution.blocked(full)}."
            if others
            else f", and {self.solution.blocked(full)}."
        )
        return [finding(text, [*full, *((m.type, m.name) for m in others)])]

    def _unit_over_time(self, ref: tuple[str, str]) -> list[Finding]:
        type_, name = ref
        power, high, low = self.solution.series(ref)
        capacity = self.solution.built(ref)
        hours = self.solution.energy_hours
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
            and name in components(self.solution.n, type_).dynamic["p_max_pu"]
        )
        unused = np.clip(high - power, 0, None)
        if varies and (unused > near).any():
            lost, possible = unused @ hours, high @ hours
            worst = int(np.argmax(unused))
            amount = self.solution.amounts.get(
                components(self.solution.n, type_).static.at[name, "bus"], units.ENERGY
            )
            text = (
                f"{size(lost)} {amount} are not used, {100 * lost / possible:.1f} % of "
                "what was available. The most at "
                f"{when(self.solution.n.snapshots, worst)}."
            )
            found.append(finding(text, [ref]))
            if self.solution.has_prices:
                rate = self.solution.rate(ref)
                found += self._curtailed(
                    ref, self.solution.units.at(worst), float(unused[worst]), rate
                )
                found[-1]["text"] = f"At that time: {found[-1]['text']}"
        return found

    def _storage(self, ref: tuple[str, str], t: int | None) -> list[Finding]:
        _, name = ref
        if self._position(ref) < 0:
            return [self._missing(ref)]
        power, level = self.solution.levels(ref)
        rate, most = self.solution.rate(ref), float(np.abs(power).max())
        amount = rate + "h" if not rate.endswith("/h") else rate.removesuffix("/h")
        price = self.solution.bus_price(ref)
        near = tolerance(most)
        gives, takes = power > near, power < -near
        if not gives.any() and not takes.any():
            return [finding(f"{name} is not used at all.", [ref])]
        if t is None:
            hours = self.solution.energy_hours
            energy = float((power * hours)[gives].sum())
            text = f"{name} gives {size(energy)} {amount} in all"
            if self.solution.has_prices and gives.any() and takes.any():
                sold = np.average(price[gives], weights=(power * hours)[gives])
                bought = np.average(price[takes], weights=-(power * hours)[takes])
                text += (
                    f". It stores when the price is {money(bought)} on average, and "
                    f"gives at {money(sold)}"
                )
            return [finding(f"{text}.", [ref])]
        if not self.solution.has_prices:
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
        others = self.solution.times(ref, t, -1 if gives[t] else 1, "empty")
        if others:
            times = listed([when(self.solution.n.snapshots, i) for i in others])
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
        static = components(self.solution.n, type_).static
        flow = output(self.solution.n, type_, "p0")[name].to_numpy(float)
        limit = self.solution.input(ref, "s_max_pu") * float(
            static.at[name, "s_nom_opt"]
        )
        bus0, bus1 = str(static.at[name, "bus0"]), str(static.at[name, "bus1"])
        full = np.abs(flow) >= limit - tolerance(limit)
        rate, hours = self.solution.rate(ref), self.solution.energy_hours
        prices = self.solution.units.prices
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
            if self.solution.has_prices:
                mean = float(
                    np.abs(gap) @ self.solution.hours / self.solution.hours.sum()
                )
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
        if not self.solution.has_prices:
            return found
        toll = 0.0
        if full[t]:
            moment = self.solution.units.at(t)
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
