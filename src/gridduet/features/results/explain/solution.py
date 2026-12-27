"""What the explanations read from a run."""

import numpy as np
import pandas as pd
import pypsa

from gridduet.core.catalogue import CATALOGUE
from gridduet.core.grid import components
from gridduet.features.results import units
from gridduet.features.results.explain.marginal import Units, tolerance, units_of
from gridduet.features.results.explain.wording import listed
from gridduet.features.results.facts import facts
from gridduet.features.results.tables import hours_of, output


class Solution:
    """A run, and what several explanations need to know of it."""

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

    def blocked(self, full: list[tuple[str, str]]) -> str:
        """That lines and links are full, or not there at all."""
        built = [self.built(ref) > tolerance(0.0) for ref in full]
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

    def built(self, ref: tuple[str, str]) -> float:
        return float(
            components(self.n, ref[0]).static.at[ref[1], self.size_attribute(ref)]
        )

    def _global_limits(self) -> list[tuple[str, set[str]]]:
        """The binding limits on emissions or on the energy of a carrier.

        Each with the carriers that it is about.
        """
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

    def limit_of(self, carrier: str) -> list[str]:
        return [name for name, among in self.limits if carrier in among]

    def levels(self, ref: tuple[str, str]) -> tuple[np.ndarray, np.ndarray]:
        type_, name = ref
        attr = "e" if type_ == "Store" else "state_of_charge"
        power = output(self.n, type_, "p")[name].to_numpy(float)
        return power, output(self.n, type_, attr)[name].to_numpy(float)

    def input(self, ref: tuple[str, str], attr: str) -> np.ndarray:
        """An input over all of the time."""
        type_, name = ref
        c = components(self.n, type_)
        if attr in c.dynamic and name in c.dynamic[attr]:
            return c.dynamic[attr][name].to_numpy(float)
        return np.full(len(self.n.snapshots), float(c.static.at[name, attr]))

    def bus_price(self, ref: tuple[str, str]) -> np.ndarray:
        bus = components(self.n, ref[0]).static.at[ref[1], "bus"]
        return self.units.prices[bus].to_numpy(float)

    def times(self, ref: tuple[str, str], t: int, step: int, gate: str) -> list[int]:
        """Moments before (-1) or after (1) that do the opposite with the energy.

        Until the storage is empty or full in between, as `gate` says: energy cannot be
        kept over an empty moment, and no more of it over a full one.
        """
        static = components(self.n, ref[0]).static
        power, level = self.levels(ref)
        most = float(static.at[ref[1], self.size_attribute(ref)])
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

    def size_attribute(self, ref: tuple[str, str]) -> str:
        return f"{CATALOGUE[ref[0]].capacity}_opt"

    def rate(self, ref: tuple[str, str]) -> str:
        """The unit of its power, such as MW."""
        static = components(self.n, ref[0]).static
        bus = static.at[ref[1], "bus" if "bus" in static else "bus0"]
        return units.rate(str(self.amounts.get(bus, units.ENERGY)))

    def series(self, ref: tuple[str, str]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The power of a unit, and the most and the least that it can give."""
        type_, name = ref
        c = components(self.n, type_)
        attr = "p" if type_ != "Link" or not c.dynamic["p"].empty else "p0"
        capacity = float(c.static.at[name, self.size_attribute(ref)])
        power = output(self.n, type_, attr)[name].to_numpy(float)
        high = self.input(ref, "p_max_pu") * capacity
        return power, high, self.input(ref, "p_min_pu") * capacity
