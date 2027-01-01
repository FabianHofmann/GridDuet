"""Compare networks, runs, scenarios and investment periods in the statistics.

Each case is a simple network with statistics of its own. The expected value of all
scenarios and the sum of all periods are cases, too, which add up those of others.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import product
from typing import Literal

import pandas as pd
import pypsa

from gridduet.core import groups, parts
from gridduet.core.grid import ActionError
from gridduet.core.parts import Cases, Dimension
from gridduet.core.refs import GroupRef, Shown
from gridduet.core.session import require_few_cases
from gridduet.features.results import carriers
from gridduet.features.results.facts import Rows

EXPECTED, TOTAL = "\0expected", "\0total"
"""The keys of the cases that add up others."""
LABELS = {EXPECTED: "Expected", TOTAL: "All periods"}
DIMENSIONS: dict[Dimension, str] = {
    "network": "Network",
    "run": "Run",
    "scenario": "Scenario",
    "period": "Period",
}
WITHOUT: dict[Dimension, str] = {
    "network": "",
    "run": "Not varied",
    "scenario": "No scenarios",
    "period": "No periods",
}
"""What stands for itself, beside networks that have them."""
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


def members_of(n: pypsa.Network, chosen: Sequence[GroupRef]) -> set[tuple[str, str]]:
    """What belongs to these groups. A composite stands for its parts."""
    found: set[tuple[str, str]] = set()
    for one in chosen:
        if one.group == groups.COMPOSITE:
            found.add((groups.COMPOSITE_TYPE, one.label))
        elif one.group == groups.KIND:
            names = groups.of_kind(n, one.label)
            found |= {(groups.COMPOSITE_TYPE, name) for name in names}
        elif groups.exists(n, one.group):
            found |= set(groups.members(n, one.group).get(one.label, []))
    return found


Key = tuple[str, str, str, str]
"""The network, the run, the scenario and the period of a case."""


@dataclass(frozen=True)
class Case:
    """One network in one run, scenario and period. Empty for what the network lacks."""

    key: Key
    sources: tuple[Source, ...]

    @property
    def known(self) -> Rows:
        return self.sources[0].known

    def of(self, dimension: Dimension) -> str:
        return self.key[list(DIMENSIONS).index(dimension)]


@dataclass(frozen=True)
class Comparison:
    """Several cases, in the order of the charts."""

    cases: tuple[Case, ...]
    difference: Dimension | None = None
    networks: Mapping[str, str] = field(default_factory=dict)
    """What to call them, by their key."""
    in_groups: tuple[GroupRef, ...] = ()
    """Selected as a whole, so that they have other members in another network."""
    home: str = ""
    """The network in which something is selected."""
    own_members: frozenset[tuple[str, str]] = frozenset()
    """What the groups have there. In the others it counts only if it is a member."""
    first: Mapping[Dimension, Sequence[str]] = field(default_factory=dict)
    """The order in which each dimension was asked for. A network can lack some."""
    notes: tuple[str, ...] = ()
    """What the human must know to read the comparison."""

    @property
    def known(self) -> Rows:
        """Those of one case, for all that is the same in each of them."""
        return self.cases[0].known

    @property
    def sources(self) -> list[Rows]:
        """All statistics that count in any case, once."""
        found = {id(x.known): x.known for case in self.cases for x in case.sources}
        return list(found.values())

    @property
    def each_network(self) -> list[Rows]:
        """One of the statistics of each network."""
        return list({case.key[0]: case.known for case in self.cases}.values())

    def chosen_in(self, known: Rows, chosen: list[Shown] | None) -> list[Shown] | None:
        """What is selected in one of the networks."""
        if not self.in_groups:
            return chosen
        picked = {(ref.type, ref.name) for ref in chosen or []}
        owners = {
            case.key[0]
            for case in self.cases
            if any(source.known is known for source in case.sources)
        }
        if self.home not in owners:
            picked -= self.own_members
        for ref in self.in_groups:
            if ref.group in known.lent_members:
                picked |= set(known.lent_members[ref.group].get(ref.label, []))
            else:
                picked |= members_of(known.n, [ref])
        return [Shown(type=type_, name=name) for type_, name in sorted(picked)]  # type: ignore[arg-type]

    def lent_notes(self, *keys: str | None) -> list[str]:
        """Which of these groups are those of the shown network."""
        used = {*keys, *(ref.group for ref in self.in_groups)}
        found = {
            (self.networks[case.key[0]], group): None
            for case in self.cases
            for group in case.known.lent_members
            if group in {str(key).removeprefix("not ") for key in used}
        }
        return [
            f"'{name}' has no group '{group}', so it has that of the shown network here"
            for name, group in found
        ]

    def keys(self, dimension: Dimension) -> list[str]:
        return list(dict.fromkeys(case.of(dimension) for case in self.cases))

    def is_mixed(self, dimension: Dimension) -> bool:
        """Some cases have another run or scenario than others, or none."""
        return len(self.keys(dimension)) > 1

    def title(self, dimension: Dimension, key: str) -> str:
        if dimension == "network":
            return self.networks.get(key, key)
        return LABELS.get(key, key) or WITHOUT[dimension]

    @property
    def reference_key(self) -> str:
        """The network, run, scenario or period to subtract."""
        assert self.difference is not None
        keys = self.keys(self.difference)
        wanted = [k for k in self.first.get(self.difference, ()) if k in keys]
        return next((key for key in [*wanted, *keys] if key), keys[0])

    def reference(self, index: int) -> int | None:
        """The case to subtract from this one, or None if there is none."""
        if self.difference is None:
            return None
        first = self.reference_key
        case = self.cases[index]
        if case.of(self.difference) == first:
            return None
        candidates = [
            i
            for i, other in enumerate(self.cases)
            if other.of(self.difference) == first
        ]
        for dimension in DIMENSIONS:
            if dimension == self.difference:
                continue
            key = case.of(dimension)
            same = [i for i in candidates if self.cases[i].of(dimension) == key]
            if not same and dimension != "network":
                # What has no scenarios stands for itself beside each of them.
                other = {self.cases[i].of(dimension) for i in candidates}
                if other == {""} or (key == "" and len(other) == 1):
                    same = candidates
            candidates = same
        return candidates[0] if candidates else None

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
            self.title(dimension, case.of(dimension))
            for dimension in DIMENSIONS
            if dimension != group_by
            and case.of(dimension)
            and len({self.cases[i].of(dimension) for i in self.shown}) > 1
        ]
        return ", ".join(names)

    def names(self) -> list[str]:
        """What tells the cases of a chart apart, or what the only one is."""
        if len(self.shown) > 1:
            return [self.label(i) for i in self.shown]
        return [self.full_name(i) for i in self.shown]

    def full_name(self, index: int) -> str:
        case, with_network = self.cases[index], len(self.keys("network")) > 1
        return ", ".join(
            self.title(dimension, case.of(dimension))
            for dimension in DIMENSIONS
            if case.of(dimension) and (dimension != "network" or with_network)
        )

    def say_left_out(self) -> "Comparison":
        """Name the cases without another one to subtract, or fail if all are."""
        if self.difference is None:
            return self
        shown = self.shown
        names = [
            self.full_name(i)
            for i, case in enumerate(self.cases)
            if i not in shown and case.of(self.difference) != self.reference_key
        ]
        if not names:
            return self
        listed = "; ".join(names)
        if not shown:
            raise ActionError(
                f"There is no single case to subtract from {listed}. Choose scenarios "
                "and periods that the networks share, or show the values."
            )
        note = f"Left out, because there is no single case to subtract: {listed}"
        return replace(self, notes=(*self.notes, note))

    @property
    def relative_to(self) -> str | None:
        if self.difference is None:
            return None
        return self.title(self.difference, self.reference_key)

    def without_total(self) -> "Comparison":
        """Only single periods, for what cannot be added up over them."""
        cases = tuple(case for case in self.cases if case.of("period") != TOTAL)
        left = replace(self, cases=cases)
        if self.difference is not None and len(left.keys(self.difference)) < 2:
            return replace(left, difference=None)
        return left

    def differing_lengths(self) -> list[str]:
        """Sums over a year and over a week say little next to each other."""
        years = {
            self.title("network", case.key[0]): sum(
                source.probability * source.years for source in case.sources
            )
            for case in self.cases
            if case.of("period") in {"", TOTAL}
        }
        hours = {
            self.title("network", case.key[0]): round(
                float(case.known.n.snapshot_weightings.generators.sum()), 6
            )
            for case in self.cases
        }
        found = []
        for unit, amounts in (("hours", hours), ("years", years)):
            if len({round(value, 6) for value in amounts.values()}) > 1:
                listed = ", ".join(f"{k}: {value:,g}" for k, value in amounts.items())
                found.append(
                    f"The networks cover different numbers of {unit} ({listed})"
                )
        return found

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
        if not key:
            return carriers.OTHER
        keys = [name for name in self.keys(dimension) if name and name not in LABELS]
        return carriers.PALETTE[keys.index(key) % len(carriers.PALETTE)]


Read = Callable[[str, str | None, int | None], tuple[Rows, pypsa.Network]]


@dataclass(frozen=True)
class Compared:
    """One network. `read` gives its statistics in a run, scenario and period."""

    key: str
    name: str
    n: pypsa.Network
    read: Read
    runs: Sequence[str] = ()
    """Those of its sensitivity that have a solution, in their order."""
    shown_run: str = ""
    """The one that `n` is from, or empty for the network itself."""


def runs_of(each: Compared, wanted: Cases) -> list[str]:
    """The wanted ones that a network has, or else what it shows."""
    return [name for name in each.runs if name in wanted.runs] or [each.shown_run]


def scenarios_of(
    n: pypsa.Network, wanted: Cases
) -> list[tuple[str, list[tuple[str | None, float]]]]:
    """The wanted ones that a network has, each with those that it adds up."""
    known = {each["name"]: each["weight"] for each in parts.scenarios(n)}
    if not known:
        return [("", [(None, 1.0)])]
    found: list[tuple[str, list[tuple[str | None, float]]]] = [
        (name, [(name, 1.0)]) for name in wanted.scenarios if name in known
    ]
    return [*found, (EXPECTED, list(known.items()))] if wanted.expected else found


def periods_of(
    n: pypsa.Network, wanted: Cases
) -> list[tuple[str, list[tuple[int | None, float, float]]]]:
    known = {p["year"]: (p["year"], p["years"], p["weight"]) for p in parts.periods(n)}
    if not known:
        return [("", [(None, 1.0, 1.0)])]
    found: list[tuple[str, list[tuple[int | None, float, float]]]] = [
        (str(year), [(year, 1.0, 1.0)]) for year in wanted.periods if year in known
    ]
    return [*found, (TOTAL, list(known.values()))] if wanted.total else found


def compare(
    wanted: Cases,
    networks: Sequence[Compared],
    in_groups: Sequence[GroupRef] = (),
    notes: Sequence[str] = (),
    tells_periods: bool = True,
) -> Comparison:
    """All combinations of what is wanted, as far as the networks have them.

    Without `tells_periods`, nobody has asked for these periods in particular.
    """
    require_few_cases(
        sum(
            len(runs_of(each, wanted))
            * len(scenarios_of(each.n, wanted))
            * len(periods_of(each.n, wanted))
            for each in networks
        )
    )
    cases, notes = [], list(notes)
    for each in networks:
        by_scenario, by_period = (
            scenarios_of(each.n, wanted),
            periods_of(each.n, wanted),
        )
        if len(networks) > 1:
            lacking = [
                *(f"scenario '{name}'" for name in wanted.scenarios),
                *(f"period {year}" for year in wanted.periods if tells_periods),
            ]
            has = {f"scenario '{key}'" for key, _ in by_scenario}
            has |= {f"period {key}" for key, _ in by_period}
            lacking = [
                name
                for name in lacking
                if name not in has
                and (each.n.has_scenarios if name[0] == "s" else each.n.has_periods)
            ]
            if lacking:
                notes.append(f"'{each.name}' has no {' and no '.join(lacking)}")
        cases += [
            Case(
                (each.key, run, scenario, period),
                tuple(
                    Source(*each.read(run, name, year), probability, years, objective)
                    for (name, probability), (year, years, objective) in product(
                        names, all_years
                    )
                ),
            )
            for run, (scenario, names), (period, all_years) in product(
                runs_of(each, wanted), by_scenario, by_period
            )
        ]
    if not cases:
        raise ActionError("None of the networks has these scenarios and periods.")
    found = Comparison(
        tuple(cases),
        wanted.difference,
        {each.key: each.name for each in networks},
        tuple(in_groups),
        notes=tuple(notes),
        first={
            "run": tuple(wanted.runs),
            "scenario": (*wanted.scenarios, EXPECTED),
            "period": (*map(str, wanted.periods), TOTAL),
            "network": () if wanted.reference is None else (str(wanted.reference),),
        },
    )
    if found.difference and len(found.keys(found.difference)) < 2:
        return replace(found, difference=None)
    return found


def add_up(tables: Sequence[pd.DataFrame], weights: Sequence[float]) -> pd.DataFrame:
    """A weighted sum. What only some of them have counts as zero in the others."""
    if len(tables) == 1 and weights[0] == 1.0:
        return tables[0]
    total = tables[0] * weights[0]
    for table, weight in zip(tables[1:], weights[1:], strict=True):
        total = total.add(table * weight, fill_value=0.0)
    return total
