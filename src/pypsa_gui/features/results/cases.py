"""Compare scenarios and investment periods in the statistics.

Each case is a simple network with statistics of its own. The expected value of all
scenarios and the sum of all periods are cases, too, which add up those of others.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import product
from typing import Literal

import pandas as pd
import pypsa

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.parts import Cases, Dimension, Period, Scenario
from pypsa_gui.features.results import carriers
from pypsa_gui.features.results.facts import Rows

EXPECTED, TOTAL = "\0expected", "\0total"
"""The keys of the cases that add up others."""
LABELS = {EXPECTED: "Expected", TOTAL: "All periods"}
DIMENSIONS: dict[Dimension, str] = {"scenario": "Scenario", "period": "Period"}
MOST_CASES = 24
SUM_COLOR = "#2c2521"

Weighting = Literal["years", "objective"]


@dataclass(frozen=True)
class Source:
    """Some statistics, and how much they count in a case."""

    known: Rows
    n: pypsa.Network
    """The rows do not keep their network, so this does."""
    probability: float = 1.0
    years: float = 1.0
    objective: float = 1.0

    def weight(self, weighting: Weighting) -> float:
        return self.probability * getattr(self, weighting)


@dataclass(frozen=True)
class Case:
    """One scenario and one period. Empty for what the network does not have."""

    scenario: str
    period: str
    sources: tuple[Source, ...]

    @property
    def known(self) -> Rows:
        return self.sources[0].known

    def key(self, dimension: Dimension) -> str:
        return self.scenario if dimension == "scenario" else self.period


@dataclass(frozen=True)
class Comparison:
    """Several cases of one network, in the order of the charts."""

    cases: tuple[Case, ...]
    difference: Dimension | None = None

    @property
    def known(self) -> Rows:
        """Those of one case, for all that is the same in each of them."""
        return self.cases[0].known

    @property
    def sources(self) -> list[Rows]:
        """All statistics that count in any case, once."""
        found = {id(x.known): x.known for case in self.cases for x in case.sources}
        return list(found.values())

    def keys(self, dimension: Dimension) -> list[str]:
        return list(dict.fromkeys(case.key(dimension) for case in self.cases))

    def reference(self, index: int) -> int | None:
        """The case to subtract from this one, or None if this is such a case."""
        if self.difference is None:
            return None
        case, first = self.cases[index], self.keys(self.difference)[0]
        if case.key(self.difference) == first:
            return None
        pair = (
            (first, case.period)
            if self.difference == "scenario"
            else (case.scenario, first)
        )
        pairs = [(other.scenario, other.period) for other in self.cases]
        return pairs.index(pair)

    @property
    def shown(self) -> list[int]:
        """The cases that a chart has marks for: not what it subtracts."""
        everything = range(len(self.cases))
        if self.difference is None:
            return list(everything)
        return [i for i in everything if self.reference(i) is not None]

    def label(self, index: int, group_by: str | None = None) -> str:
        """What tells this case from the others, apart from what a chart groups by."""
        case = self.cases[index]
        names = [
            LABELS.get(case.key(dimension), case.key(dimension))
            for dimension in DIMENSIONS
            if dimension != group_by
            and len({self.cases[i].key(dimension) for i in self.shown}) > 1
        ]
        return ", ".join(names)

    def names(self) -> list[str]:
        """What all cases of a chart are called, also if there is only one."""
        shown = [self.cases[i] for i in self.shown]
        keys = [[key for key in (c.scenario, c.period) if key] for c in shown]
        return [", ".join(LABELS.get(key, key) for key in each) for each in keys]

    @property
    def relative_to(self) -> str | None:
        if self.difference is None:
            return None
        first = self.keys(self.difference)[0]
        return LABELS.get(first, first)

    def first(self) -> "Comparison":
        return Comparison(self.cases[:1])

    def without_total(self) -> "Comparison":
        """Only single periods, for what cannot be added up over them."""
        cases = tuple(case for case in self.cases if case.period != TOTAL)
        left = {case.period for case in cases}
        is_alone = self.difference == "period" and len(left) < 2
        return Comparison(cases, None if is_alone else self.difference)

    def subtract(self, cells: pd.DataFrame, fill: float | None) -> pd.DataFrame:
        """The columns that a chart shows, from one column for each case.

        `fill` is for what only one of the two cases has: zero for a sum, but nothing
        for a mean, which has no difference then.
        """
        cells = cells.reindex(columns=range(len(self.cases)))
        if self.difference is None:
            return cells
        found = {}
        for i in self.shown:
            first = cells[self.reference(i)]
            found[i] = cells[i].sub(first, fill_value=fill)
        return pd.DataFrame(found, index=cells.index)

    def paint(self, dimension: Dimension, key: str) -> str:
        """The same colour for a scenario or a period in all charts."""
        if key in LABELS:
            return SUM_COLOR
        keys = [name for name in self.keys(dimension) if name not in LABELS]
        return carriers.PALETTE[keys.index(key) % len(carriers.PALETTE)]


def compare(
    wanted: Cases,
    scenarios: Sequence[Scenario],
    periods: Sequence[Period],
    read: Callable[[str | None, int | None], tuple[Rows, pypsa.Network]],
) -> Comparison:
    """All pairs of the wanted scenarios and periods. `read` gives those of one pair."""
    by_scenario: list[tuple[str, list[tuple[str | None, float]]]] = [
        (name, [(name, 1.0)]) for name in wanted.scenarios
    ]
    if wanted.expected:
        by_scenario.append((EXPECTED, [(s["name"], s["weight"]) for s in scenarios]))
    by_period: list[tuple[str, list[tuple[int | None, float, float]]]] = [
        (str(year), [(year, 1.0, 1.0)]) for year in wanted.periods
    ]
    if wanted.total:
        by_period.append(
            (TOTAL, [(p["year"], p["years"], p["weight"]) for p in periods])
        )
    by_scenario = by_scenario or [("", [(None, 1.0)])]
    by_period = by_period or [("", [(None, 1.0, 1.0)])]
    if len(by_scenario) * len(by_period) > MOST_CASES:
        raise ActionError(f"Compare at most {MOST_CASES} cases at once.")
    cases = [
        Case(
            scenario,
            period,
            tuple(
                Source(*read(name, year), probability, years, objective)
                for (name, probability), (year, years, objective) in product(
                    names, all_years
                )
            ),
        )
        for (scenario, names), (period, all_years) in product(by_scenario, by_period)
    ]
    return Comparison(tuple(cases), wanted.difference)


def add_up(tables: Sequence[pd.DataFrame], weights: Sequence[float]) -> pd.DataFrame:
    """A weighted sum. What only some of them have counts as zero in the others."""
    if len(tables) == 1 and weights[0] == 1.0:
        return tables[0]
    total = tables[0] * weights[0]
    for table, weight in zip(tables[1:], weights[1:], strict=True):
        total = total.add(table * weight, fill_value=0.0)
    return total
