"""Say why a component is as large as it is."""

import math

import numpy as np
import pandas as pd

from gridduet.core.catalogue import CATALOGUE
from gridduet.core.grid import bus_attributes, components
from gridduet.features.results.explain.marginal import CONVERTERS, PASSIVE, tolerance
from gridduet.features.results.explain.solution import Solution
from gridduet.features.results.explain.wording import (
    SAME,
    Finding,
    finding,
    listed,
    size,
    when,
)
from gridduet.features.results.facts import first_port


class Capacity:
    """Why a component is as large as it is."""

    def __init__(self, solution: Solution) -> None:
        self.solution = solution

    def explain(self, ref: tuple[str, str]) -> list[Finding]:
        type_, name = ref
        static = components(self.solution.n, type_).static
        size_ = str(CATALOGUE[type_].capacity)
        built = float(static.at[name, f"{size_}_opt"])
        unit = self.solution.rate(ref)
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
        cost = self._once(self.solution.facts.capital_cost, ref) + self._once(
            self.solution.facts.fixed_cost, ref
        )
        if built <= near:
            return [finding(self._not_built(ref), [ref])]
        where = ""
        if math.isfinite(high) and built >= high - tolerance(high):
            where = ", the most that is allowed. More would pay off"
        elif low > 0 and built <= low + tolerance(low):
            where = ", the least that is allowed. Less would do"
        found = [finding(f"{size(built)} {unit} are built{where}.", [ref])]
        if not self.solution.has_prices or type_ in PASSIVE:
            return found
        ports = self.solution.facts.rows.loc[[type_]]
        ports = ports[ports.index.get_level_values(1) == name]
        earned = float(self.solution.facts.revenue.reindex(ports.index).sum())
        spent = self._once(self.solution.facts.operating_cost, ref)
        text = f"It earns {size(earned - spent)} above its operating cost"
        limit = self.solution.limit_of(str(static.at[name, "carrier"]))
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
        key = (*ref, first_port(self.solution.n, ref[0]))
        value = float(values.get(key, 0.0))
        return 0.0 if math.isnan(value) else value

    def _rent_over_time(self, ref: tuple[str, str]) -> np.ndarray | None:
        """What one more MWh of a unit would earn above its cost, at each moment."""
        type_, name = ref
        if type_ == "Generator":
            earned = self.solution.bus_price(ref) * self.solution.input(ref, "sign")
        elif type_ in CONVERTERS:
            static = components(self.solution.n, type_).static
            earned = np.zeros(len(self.solution.hours))
            for attr in bus_attributes(self.solution.n, type_):
                bus, port = static.at[name, attr], attr[3:]
                if not bus:
                    continue
                if type_ == "Process":
                    gives = self.solution.input(ref, f"rate{port}")
                elif port == "0":
                    gives = np.full(len(self.solution.hours), -1.0)
                else:
                    gives = self.solution.input(
                        ref, f"efficiency{'' if port == '1' else port}"
                    )
                earned = earned + gives * self.solution.units.prices[bus].to_numpy(
                    float
                )
        else:
            return None
        return np.asarray(earned - self.solution.input(ref, "marginal_cost"))

    def _not_built(self, ref: tuple[str, str]) -> str:
        type_, name = ref
        rent = self._rent_over_time(ref) if self.solution.has_prices else None
        if rent is None:
            return f"Nothing is built of {name}: it would not pay off."
        available = self.solution.input(ref, "p_max_pu")
        gain = float(np.clip(rent, 0, None) * available @ self.solution.hours)
        cost = float(components(self.solution.n, type_).static.at[name, "capital_cost"])
        static = components(self.solution.n, type_).static
        most = float(static.at[name, f"{CATALOGUE[type_].capacity}_max"])
        if most <= tolerance(0.0):
            return f"Nothing is built of {name}, because the most allowed is 0."
        if gain > 1.01 * cost + SAME:
            limit = self.solution.limit_of(
                str(components(self.solution.n, type_).static.at[name, "carrier"])
            )
            why = (
                f"the limit {listed(limit)} keeps it out"
                if limit and type_ == "Generator"
                else "something else keeps it out, such as a limit or another period"
            )
            return (
                f"Nothing is built of {name}. 1 {self.solution.rate(ref)} would cost "
                f"{size(cost)} and earn {size(gain)} above its operating cost, but "
                f"{why}."
            )
        return (
            f"Nothing is built of {name}: 1 {self.solution.rate(ref)} would cost "
            f"{size(cost)}, but earn only {size(gain)} above its operating cost."
        )

    def _best_times(self, ref: tuple[str, str], total: float) -> list[Finding]:
        """Say if a few moments pay for the capacity."""
        rent = self._rent_over_time(ref)
        if rent is None or total <= 0:
            return []
        power, _, _ = self.solution.series(ref)
        earned = np.clip(rent * power, 0, None) * self.solution.hours
        if earned.sum() <= 0:
            return []
        order = np.argsort(-earned)
        needed = int(np.searchsorted(np.cumsum(earned[order]), 0.8 * earned.sum())) + 1
        share = (
            100 * self.solution.hours[order[:needed]].sum() / self.solution.hours.sum()
        )
        best = when(self.solution.n.snapshots[int(order[0])])
        text = (
            f"80 % of that comes from {share:.0f} % of the time. The best moment is "
            f"{best}."
        )
        return [finding(text)]
