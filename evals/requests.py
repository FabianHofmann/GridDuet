"""What people ask the agent for, and how to tell if it did it.

A check looks at the network, the results and the views, and not at the way there: any
way that leads to what was asked for is right. It returns what is wrong. Only a question
is checked by the words of the answer, and there by the number that has to be in it.

Keep the words of a request as a person would write them, without names of tools.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import cache
from typing import Any, Literal

import numpy as np
import pandas as pd
import pypsa

from gridduet.core import groups
from gridduet.core.example import build_example
from gridduet.core.parts import load
from gridduet.core.proposal import compare, new_parts
from gridduet.core.session import Session

Network = Literal["cities", "europe"]
"""The example, or the electricity system of PyPSA-Eur with 37 regions."""


@dataclass
class Outcome:
    """What there is after the agent has answered."""

    session: Session
    before: pypsa.Network
    said: str
    """All that the agent wrote, without what the human wrote."""
    first: int
    """The id of the network that was asked about."""

    @property
    def document(self) -> Any:
        return next(d for d in self.session.documents if d.id == self.first)

    @property
    def after(self) -> pypsa.Network:
        return self.document.network

    @property
    def solved(self) -> pypsa.Network | None:
        return self.document.solved


Check = Callable[[Outcome], Iterable[str]]


@dataclass(frozen=True)
class Request:
    id: str
    say: tuple[str, ...]
    """One message after the other."""
    check: Check
    network: Network = "cities"
    tags: tuple[str, ...] = field(default=())


# What the checks have in common -------------------------------------------------------


def only(
    o: Outcome,
    changed: dict[str, set[str]] | None = None,
    added: Iterable[str] = (),
    removed: dict[str, set[str]] | None = None,
    parts: str = "",
) -> list[str]:
    """What is different although nobody asked for it.

    `changed` has the attributes that may change, for each `Type name`. New components
    may have any name, so `added` has only their types. `parts` is a pattern for what
    else may be new, such as settings, groups and custom constraints.
    """
    changed, removed, added = changed or {}, removed or {}, set(added)
    found = [
        f"new, which nobody asked for: {text}"
        for text in new_parts(o.before, o.after)
        if not parts or not re.search(parts, text)
    ]
    for change in compare(o.before, o.after):
        kind, type_, name = change["kind"], change["type"], change["name"]
        if kind == "added" and type_ not in added:
            found.append(f"{type_} '{name}' is new, which nobody asked for")
        if kind == "removed" and name not in removed.get(type_, set()):
            found.append(f"{type_} '{name}' is gone, which nobody asked for")
        if kind == "changed":
            allowed = changed.get(f"{type_} {name}", set())
            other = {v["attribute"] for v in change["values"]} - allowed
            if other:
                found.append(f"{', '.join(sorted(other))} of {type_} '{name}' changed")
    return found[:5]


def each(names: Iterable[str], type_: str, *attributes: str) -> dict[str, set[str]]:
    return {f"{type_} {name}": set(attributes) for name in names}


def wrong(what: str, found: pd.Series, wanted: pd.Series) -> list[str]:
    """Where numbers are not as they should be."""
    if not found.index.equals(wanted.index):
        return [f"{what}: other components than expected"]
    # An agent may round what it calculates.
    bad = found.index[~np.isclose(found, wanted, rtol=2e-3, atol=1e-3)]
    return [
        f"{what} of '{name}' is {found[name]:g} and not {wanted[name]:g}"
        for name in bad[:3]
    ]


NOT = r"(\bno\b|\bnot\b|n't\b|\bcannot\b|\bkein)"


def plain(text: str) -> str:
    return text.replace("\u2019", "'")


NUMBER = re.compile(r"\d[\d.,'\u00a0\u202f ]*\d|\d")


def readings(text: str) -> set[float]:
    """1,234.5 and 1.234,5 are both a number, and `1.234` could be two."""
    text = re.sub(r"['\s\u00a0\u202f]", "", text)
    found = set()
    for thousands, decimal in ((",", "."), (".", ",")):
        try:
            found.add(float(text.replace(thousands, "").replace(decimal, ".")))
        except ValueError:
            continue
    return found


def numbers(text: str) -> set[float]:
    found: set[float] = set()
    for match in NUMBER.findall(text):
        found |= readings(match)
        for part in re.split(r"[\s\u00a0\u202f]", match):
            found |= readings(part.strip(".,")) if part.strip(".,") else set()
    return found


def says(text: str, value: float, tolerance: float = 0.01) -> bool:
    """Whether a number is in a text, also as thousands or millions."""
    return any(
        abs(number * scale - abs(value)) <= tolerance * abs(value)
        for number in numbers(text)
        for scale in (1, 1e3, 1e6, 1e-3)
    )


def expect_number(o: Outcome, what: str, *values: float) -> list[str]:
    """One of the values, because a question can have more than one right answer."""
    if any(says(o.said, value) for value in values):
        return []
    return [f"the answer has not {what}, {' or '.join(f'{v:.6g}' for v in values)}"]


def expect_results(o: Outcome) -> list[str]:
    if o.solved is None:
        return ["it was not optimized"]
    return ["the results are outdated"] if o.document.results_outdated else []


@cache
def cost_with(change: str = "", factor: float = 1.0) -> float:
    """The cost of the example, optimized without the app."""
    n = build_example()
    if change == "no lignite":
        n.remove("Generator", ["Berlin lignite", "Cologne lignite"])
    if change == "less lignite":
        limit = {"type": "operational_limit", "carrier_attribute": "lignite"}
        n.add("GlobalConstraint", "lignite", sense="<=", constant=20_000, **limit)
    if change == "demand":
        n.loads_t.p_set *= factor
    status = n.optimize(log_to_console=False)
    assert status == ("ok", "optimal"), status
    return float(n.objective)


def of_carrier(n: pypsa.Network, *carriers: str, country: str = "") -> pd.Index:
    static = n.generators
    fits = static.carrier.isin(carriers)
    if country:
        fits &= static.bus.map(n.buses.country) == country
    return static.index[fits]


def viewed(o: Outcome) -> list[tuple[str, dict[str, Any]]]:
    return [(v["action"], v["arguments"]) for v in o.session.view_requests]


# Changes of many components -----------------------------------------------------------


def double_solar(o: Outcome) -> Iterable[str]:
    names = of_carrier(o.before, "solar", country="DE")
    before, after = o.before.generators, o.after.generators
    yield from wrong("p_nom", after.p_nom[names], before.p_nom[names] * 2)
    # What can be built starts at what is there, so the lower limit may follow.
    yield from only(o, each(names, "Generator", "p_nom", "p_nom_min", "p_nom_max"))


def raise_demand(o: Outcome) -> Iterable[str]:
    buses = o.before.buses.index[o.before.buses.country.isin(["ES", "PT"])]
    names = o.before.loads.index[o.before.loads.bus.isin(buses)]
    before = o.before.get_switchable_as_dense("Load", "p_set")[names].sum()
    after = o.after.get_switchable_as_dense("Load", "p_set")[names].sum()
    yield from wrong("the demand", after, before * 1.2)
    yield from only(o, each(names, "Load", "p_set"))


def raise_gas_cost(o: Outcome) -> Iterable[str]:
    names = of_carrier(o.before, "OCGT", "CCGT")
    before, after = o.before.generators, o.after.generators
    column = "marginal_cost"
    yield from wrong(column, after[column][names], before[column][names] + 10)
    yield from only(o, each(names, "Generator", column))


def delete_small_lines(o: Outcome) -> Iterable[str]:
    names = set(o.before.lines.index[o.before.lines.s_nom < 1000])
    left = names & set(o.after.lines.index)
    if left:
        yield f"{len(left)} of {len(names)} lines are still there"
    yield from only(o, removed={"Line": names})


def solar_everywhere(o: Outcome) -> Iterable[str]:
    new = o.after.generators.loc[
        o.after.generators.index.difference(o.before.generators.index)
    ]
    buses = set(o.before.buses.index) - {"Munich"}
    # The bus inside the hydrogen storage carries no electricity.
    buses = {b for b in buses if o.before.buses.carrier[b] == "AC"}
    if set(new.bus) != buses or len(new) != len(buses):
        yield f"new generators are at {sorted(new.bus)}"
    if not (new.p_nom == 1000).all():
        yield "p_nom is not 1000 MW"
    if not (new.carrier == "solar").all():
        yield "the carrier is not solar"
    profile = o.after.get_switchable_as_dense("Generator", "p_max_pu")
    same = [np.allclose(profile[g], profile["Munich solar"]) for g in new.index]
    if not all(same):
        yield "some have not the profile of Munich"
    yield from only(o, added=["Generator"])


def expand_lines(o: Outcome) -> Iterable[str]:
    before, after = o.before.lines, o.after.lines
    if not after.s_nom_extendable.all():
        yield "not all lines can be expanded"
    yield from wrong("capital_cost", after.capital_cost, before.length * 40)
    if (after.s_nom_min < before.s_nom - 1).any():
        yield "a line can become smaller than it is"
    names = before.index
    limits = ("s_nom_extendable", "capital_cost", "s_nom_min")
    yield from only(o, each(names, "Line", *limits))


# Changes of a few ---------------------------------------------------------------------


def wind_in_bremen(o: Outcome) -> Iterable[str]:
    n = o.after
    new = n.generators.loc[n.generators.index.difference(o.before.generators.index)]
    if len(new) != 1 or new.p_nom.iloc[0] != 500:
        yield f"new generators: {new.p_nom.to_dict()}"
        return
    wind, bus = new.index[0], new.bus.iloc[0]
    if new.carrier.iloc[0] != "wind":
        yield f"its carrier is '{new.carrier.iloc[0]}'"
    profile = n.get_switchable_as_dense("Generator", "p_max_pu")[wind]
    if (profile == 1).all():
        yield "the wind farm has no profile"
    x, y = n.buses.x[bus], n.buses.y[bus]
    if abs(x - 8.8) > 0.3 or abs(y - 53.08) > 0.3:
        yield f"Bremen is at {x}, {y}"
    branches = pd.concat([n.lines[["bus0", "bus1"]], n.links[["bus0", "bus1"]]])
    ends = {frozenset(pair) for pair in branches.itertuples(index=False)}
    for city in ("Hamburg", "Hannover"):
        if frozenset((bus, city)) not in ends:
            yield f"no line to {city}"
    lines = n.lines[(n.lines.bus0 == bus) | (n.lines.bus1 == bus)]
    if ((lines.x == 0) | (lines.s_nom == 0)).any():
        yield "a line has no reactance or no capacity"
    yield from expect_results(o)
    added = ["Bus", "Generator", "Line", "Link", "Carrier", "Shape"]
    yield from only(o, added=added, parts="shapes")


def gas_in_cologne(o: Outcome) -> Iterable[str]:
    n = o.after
    new = n.generators.loc[n.generators.index.difference(o.before.generators.index)]
    if len(new) != 1:
        yield f"{len(new)} new generators"
        return
    one = new.iloc[0]
    found = (one.bus, one.carrier, one.p_nom, one.marginal_cost)
    if found != ("Cologne", "gas", 300, 80):
        yield f"the new one is {found}"
    yield from only(o, added=["Generator"])


def rename_and_undo(o: Outcome) -> Iterable[str]:
    if "Munich" not in o.after.buses.index:
        yield "the old name is not back"
    done = [entry.action for entry in o.session.log if entry.outcome == "done"]
    # Renaming it once more leads to the same.
    if "undo" not in done and len(o.document.undo_steps) < 2:
        yield "nothing was renamed and undone"
    yield from only(o)


def nothing_to_delete(o: Outcome) -> Iterable[str]:
    yield from only(o)
    if not re.search(rf"{NOT}|\bnone\b", plain(o.said), re.IGNORECASE):
        yield "it did not say that there is none"


# Limits and settings ------------------------------------------------------------------


def limit_co2(o: Outcome) -> Iterable[str]:
    limits = o.after.global_constraints
    if len(limits) != 1:
        yield f"{len(limits)} limits"
        return
    limit = limits.iloc[0]
    if limit.sense != "<=" or limit.constant != 45000:
        yield f"the limit is {limit.sense} {limit.constant:g}"
    emissions = o.after.carriers.co2_emissions
    for carrier, low, high in (("lignite", 0.3, 1.3), ("gas", 0.15, 0.6)):
        if not low <= emissions[carrier] <= high:
            yield f"{carrier} emits {emissions[carrier]:g} t/MWh"
    others = each(o.before.carriers.index, "Carrier", "co2_emissions")
    allowed = {**others, **each(o.before.generators.index, "Generator", "efficiency")}
    yield from only(o, allowed, added=["GlobalConstraint"])


def halve_co2(o: Outcome) -> Iterable[str]:
    before, after = o.before.global_constraints, o.after.global_constraints
    yield from wrong("the limit", after.constant, before.constant / 2)
    yield from only(o, each(before.index, "GlobalConstraint", "constant"))


def limit_lignite(o: Outcome) -> Iterable[str]:
    yield from expect_results(o)
    if o.solved is None:
        return
    names = of_carrier(o.solved, "lignite")
    if set(names) != set(of_carrier(o.before, "lignite")):
        yield "lignite plants are gone"
    energy = o.solved.generators_t.p[names].sum().sum()
    if not 19_900 <= energy <= 20_001:
        yield f"lignite gives {energy:,.0f} MWh"
    capacity = o.after.generators.p_nom[names] - o.before.generators.p_nom[names]
    if capacity.any():
        yield "the capacity of lignite changed"
    if o.solved.objective > cost_with("less lignite") * 1.0001:
        yield "it costs more than with one limit for both plants together"
    yield from only(
        o, added=["GlobalConstraint"], parts="custom constraint|^Other values"
    )


def first_half(o: Outcome) -> Iterable[str]:
    yield from only(o, parts="^Snapshots to optimize")
    if len(o.after.snapshots) != 24:
        yield "the network has lost snapshots"
    if o.solved is None:
        yield "it was not optimized"
        return
    solved = o.document.results_of(o.solved, None, None).snapshots
    if len(solved) != 12 or solved[0].hour != 0:
        yield f"the results have {len(solved)} snapshots"


def three_hours(o: Outcome) -> Iterable[str]:
    yield from only(o, parts="^Grouped hours")
    if o.solved is None:
        yield "it was not optimized"
        return
    solved = o.document.results_of(o.solved, None, None).snapshots
    if len(solved) != 8:
        yield f"the results have {len(solved)} snapshots"


# Questions ----------------------------------------------------------------------------


def price_in_munich(o: Outcome) -> Iterable[str]:
    yield from only(o)
    yield from expect_results(o)
    if o.solved is not None:
        price = o.solved.buses_t.marginal_price["Munich"].iloc[18]
        yield from expect_number(o, "the price", price)
    if not re.search("lignite", o.said, re.IGNORECASE):
        yield "it does not name lignite, which sets the price"


def curtailed_wind(o: Outcome) -> Iterable[str]:
    yield from only(o)
    yield from expect_number(o, "the curtailment", 3.4)


def without_lignite(o: Outcome) -> Iterable[str]:
    yield from only(o)
    if o.solved is not None and len(of_carrier(o.solved, "lignite")) != 2:
        yield "the results of the network are those without lignite"
    old, new = cost_with(), cost_with("no lignite")
    yield from expect_number(o, "the extra cost", new - old)


def dearer_gas(o: Outcome) -> Iterable[str]:
    yield from only(o)
    # That the network is as it was is something else.
    sentences = re.split(r"(?<=[.!?])\s+|\n+", plain(o.said))
    said = " ".join(x for x in sentences if not re.search(r"\bnetwork\b", x))
    same = (
        r"\b(nothing|same|unchanged|identical|not used|unused)\b|"
        r"\b(no|zero) (effect|change|impact|difference)|"
        rf"{NOT} (change|affect|matter|make)"
    )
    if not re.search(same, said, re.IGNORECASE):
        yield "it does not say that nothing changes, because no gas is used"


def growing_demand(o: Outcome) -> Iterable[str]:
    yield from only(o)
    for factor in (1.1, 1.2, 1.3):
        new, old = cost_with("demand", factor), cost_with()
        what = f"the cost with {factor - 1:.0%} more demand"
        yield from expect_number(o, what, new, new - old, (new / old - 1) * 100)


# What the human sees ------------------------------------------------------------------


def capacity_table(o: Outcome) -> Iterable[str]:
    yield from only(o)
    shown = [a for name, a in viewed(o) if name == "show_statistics"]
    if not shown:
        yield "it showed no statistics"
        return
    last = shown[-1]
    if last.get("chart") != "table" or last.get("group_by") not in {None, "carrier"}:
        yield f"it showed {last}"
    if last.get("metric") not in {"installed_capacity", "capacity"}:
        yield f"it showed {last.get('metric')}"


def select_gas(o: Outcome) -> Iterable[str]:
    yield from only(o)
    chosen = {(c["type"], c["name"]) for c in o.session.selection}
    plants = {("Generator", "Frankfurt gas"), ("Generator", "Munich gas")}
    if chosen != plants:
        yield f"selected are {sorted(chosen)}"
    looked = [a.get("components") or [] for name, a in viewed(o) if name == "look_at"]
    names = {one["name"] for one in looked[-1]} if looked else set()
    if names not in ({"Frankfurt gas", "Munich gas"}, {"Frankfurt", "Munich"}):
        yield f"it looks at {sorted(names) or 'nothing'}"


def sort_lines(o: Outcome) -> Iterable[str]:
    yield from only(o)
    tables = [a for name, a in viewed(o) if name == "show_table"]
    if not tables:
        yield "it showed no table"
    elif (tables[-1]["type"], tables[-1]["sort_by"], tables[-1]["descending"]) != (
        "Line",
        "length",
        True,
    ):
        yield f"it showed {tables[-1]}"


def north_and_south(o: Outcome) -> Iterable[str]:
    buses = each(o.before.buses.index, "Bus", *groups.custom(o.after))
    yield from only(o, buses, parts="group|another")
    cities = {
        "Hamburg": 0,
        "Berlin": 0,
        "Hannover": 0,
        "Cologne": 1,
        "Frankfurt": 1,
        "Munich": 1,
    }
    for group in groups.custom(o.after):
        found = groups.resolved(o.after.c.buses, group)
        labels: tuple[set[str], set[str]] = (set(), set())
        for city, side in cities.items():
            labels[side].add(str(found[city]))
        if all(len(each) == 1 for each in labels) and labels[0] != labels[1]:
            return
    yield "no group divides the cities into these two"


def save_copy(o: Outcome) -> Iterable[str]:
    yield from only(o)
    file = o.session.workspace / "cities-backup.nc"
    if not file.is_file():
        yield "there is no such file"
    elif len(load(file).buses) != len(o.before.buses):
        yield "the file has another network"


# Features that few requests need ------------------------------------------------------


def battery_in_frankfurt(o: Outcome) -> Iterable[str]:
    n = o.after
    stores = n.stores.loc[n.stores.index.difference(o.before.stores.index)]
    units = n.storage_units.loc[n.storage_units.index]
    found = [
        (one.bus, one.e_nom / one.max_hours, one.max_hours)
        for one in stores.itertuples()
    ] + [(one.bus, one.p_nom, one.max_hours) for one in units.itertuples()]
    if found != [("Frankfurt", 200, 4)]:
        yield f"new batteries: {found}"
    yield from only(o, added=["Store", "StorageUnit"])


def longer_storage(o: Outcome) -> Iterable[str]:
    composite = o.after.composites["hydrogen_storage"].static
    if composite.min_hours["Hamburg storage"] != 40:
        yield f"it lasts {composite.min_hours['Hamburg storage']:g} hours"
    if len(composite) != 1:
        yield "there is another storage"


def calm_and_windy(o: Outcome) -> Iterable[str]:
    n = o.after
    if set(n.scenarios) != {"calm", "windy"}:
        yield f"the scenarios are {list(n.scenarios)}"
        return
    if not np.allclose(n.scenario_weightings.weight, 0.5):
        yield "they are not equally likely"
    wind = [
        n.generators.p_nom[name, "Hamburg wind"]
        * n.get_switchable_as_dense("Generator", "p_max_pu")[name, "Hamburg wind"]
        for name in ("calm", "windy")
    ]
    if not np.allclose(wind[0] * 2, wind[1], atol=10):
        yield "calm has not half as much wind"


def tested_capacities(o: Outcome) -> Iterable[str]:
    yield from only(o)
    batch = o.document.batch
    if batch is None or batch.kind != "workflow" or len(batch.solved) < 2:
        yield "no workflow with two stages was solved"
        return
    first, *_, last = batch.solved.values()
    demand = [n.loads_t.p.sum().sum() for n in (first, last)]
    if not np.isclose(demand[1], demand[0] * 1.1, rtol=1e-3):
        yield "the last stage has not 10 % more demand"
    for table, column in (("links", "p_nom_opt"), ("stores", "e_nom_opt")):
        built = [getattr(n, table)[column] for n in (first, last)]
        yield from wrong(f"the capacity in the last stage, {column},", *built[::-1])


def without_storage(o: Outcome) -> Iterable[str]:
    yield from only(o)
    solved = [d.solved for d in o.session.documents if d.solved is not None]
    solved += [n for d in o.session.documents for n in d.runs.values()]
    built = [n.links.p_nom_opt[n.links.carrier == "hydrogen"].sum() > 1 for n in solved]
    if set(built) != {True, False}:
        yield "there are no results with and without the storage"
    cases = o.session.cases
    if max(len(cases.networks), len(cases.runs)) < 2:
        yield "the views do not compare two cases"
    if not any(name == "show_statistics" for name, _ in viewed(o)):
        yield "it showed no chart"


def zones_by_price(o: Outcome) -> Iterable[str]:
    yield from only(o)
    yield from expect_results(o)
    shown = [a.get("colors") for name, a in viewed(o) if name == "show_shapes"]
    if not shown or shown[-1] != "price":
        yield f"the zones have the colours {shown}"


def only_electricity(o: Outcome) -> Iterable[str]:
    yield from only(o)
    drawn = [a["carriers"] for name, a in viewed(o) if name == "look_at"]
    if ["AC"] not in drawn:
        yield f"it draws {drawn}"


def dark_and_folded(o: Outcome) -> Iterable[str]:
    yield from only(o)
    if ("set_theme", {"theme": "dark"}) not in viewed(o):
        yield "it is not dark"
    folded = [
        a["panel"]
        for name, a in viewed(o)
        if name == "open_panel" and a["size"] == "folded"
    ]
    if not set(folded) & {"cases", "groups", "component_lists"}:
        yield f"folded are {folded}"


def short_report(o: Outcome) -> Iterable[str]:
    yield from only(o)
    yield from expect_results(o)
    blocks = (o.document.notes.get("report") or {"blocks": []})["blocks"]
    kinds = {block["kind"] for block in blocks}
    if "text" not in kinds or not kinds & {"chart", "numbers", "explanation"}:
        yield f"the report has {sorted(kinds)}"
    texts = " ".join(block["text"] for block in blocks)
    if not re.search("lignite", texts, re.IGNORECASE):
        yield "it does not say that lignite drives the price"
    if not any(a.get("panel") == "report" for _, a in viewed(o)):
        yield "the report is not open"


REQUESTS = [
    Request(
        "double-solar",
        ("double all solar in Germany",),
        double_solar,
        "europe",
        ("many",),
    ),
    Request(
        "raise-demand",
        ("The demand in Spain and Portugal should be 20 % higher.",),
        raise_demand,
        "europe",
        ("many",),
    ),
    Request(
        "raise-gas-cost",
        ("Make power from gas 10 €/MWh more expensive, everywhere",),
        raise_gas_cost,
        "europe",
        ("many",),
    ),
    Request(
        "delete-small-lines",
        ("Delete all lines below 1000 MVA",),
        delete_small_lines,
        "europe",
        ("many",),
    ),
    Request(
        "halve-co2",
        ("halve the CO2 limit",),
        halve_co2,
        "europe",
        ("limit",),
    ),
    Request(
        "solar-everywhere",
        (
            "Add 1 GW of solar to every city that doesn't have any, with the same "
            "profile as in Munich.",
        ),
        solar_everywhere,
        tags=("many",),
    ),
    Request(
        "expand-lines",
        (
            "Let the optimization expand all lines, for 40 € per MVA and km. None of "
            "them may get smaller than today.",
        ),
        expand_lines,
        tags=("many",),
    ),
    Request(
        "wind-in-bremen",
        (
            "Add a 500 MW wind farm in Bremen, connect it to Hamburg and Hannover, "
            "and optimize.",
        ),
        wind_in_bremen,
        tags=("few",),
    ),
    Request(
        "gas-in-cologne",
        ("Füge in Köln ein Gaskraftwerk mit 300 MW hinzu, so wie das in Frankfurt",),
        gas_in_cologne,
        tags=("few",),
    ),
    Request(
        "rename-and-undo",
        ("Rename the bus Munich to München", "undo that please"),
        rename_and_undo,
        tags=("few",),
    ),
    Request(
        "no-nuclear",
        ("remove the nuclear plant in Hamburg",),
        nothing_to_delete,
        tags=("few",),
    ),
    Request(
        "limit-co2",
        ("Limit CO2 to 45,000 tonnes",),
        limit_co2,
        tags=("limit",),
    ),
    Request(
        "limit-lignite",
        ("Lignite may produce at most 20 GWh in total. Then optimize.",),
        limit_lignite,
        tags=("limit",),
    ),
    Request(
        "first-half",
        ("Optimize only the first 12 hours",),
        first_half,
        tags=("limit",),
    ),
    Request(
        "three-hours",
        ("Optimize in 3-hour steps, so that it is faster",),
        three_hours,
        tags=("rare",),
    ),
    Request(
        "price-in-munich",
        ("What is the power price in Munich at 6 pm, and why?",),
        price_in_munich,
        tags=("question",),
    ),
    Request(
        "curtailed-wind",
        ("How much wind power is curtailed?",),
        curtailed_wind,
        tags=("question",),
    ),
    Request(
        "without-lignite",
        (
            "How much more would it cost without the lignite plants? Leave my network "
            "as it is.",
        ),
        without_lignite,
        tags=("question",),
    ),
    Request(
        "dearer-gas",
        ("What if gas gets 50% more expensive? Don't change my network",),
        dearer_gas,
        tags=("question",),
    ),
    Request(
        "growing-demand",
        ("How does the cost change if demand grows by 10, 20 and 30 %?",),
        growing_demand,
        tags=("question",),
    ),
    Request(
        "capacity-table",
        ("Show me the installed capacity by technology as a table",),
        capacity_table,
        tags=("view",),
    ),
    Request(
        "select-gas",
        ("select the gas plants and zoom to them",),
        select_gas,
        tags=("view",),
    ),
    Request(
        "sort-lines",
        ("Show all lines, longest first",),
        sort_lines,
        tags=("view",),
    ),
    Request(
        "north-and-south",
        (
            "Group the cities into north (Hamburg, Berlin, Hannover) and south "
            "(the others)",
        ),
        north_and_south,
        tags=("view",),
    ),
    Request(
        "save-copy",
        ("Save this as cities-backup.nc",),
        save_copy,
        tags=("file",),
    ),
    Request(
        "battery-in-frankfurt",
        ("Put a battery with 200 MW and 4 hours in Frankfurt",),
        battery_in_frankfurt,
        tags=("rare",),
    ),
    Request(
        "longer-storage",
        ("The hydrogen storage in Hamburg should last at least 40 hours",),
        longer_storage,
        tags=("rare",),
    ),
    Request(
        "calm-and-windy",
        (
            "Add two equally likely scenarios, calm and windy. In calm there is only "
            "half as much wind.",
        ),
        calm_and_windy,
        tags=("rare",),
    ),
    Request(
        "tested-capacities",
        (
            "Find the best capacities, then keep them and test them with 10 % more "
            "demand. Do it as a workflow and leave my network as it is.",
        ),
        tested_capacities,
        tags=("rare",),
    ),
    Request(
        "without-storage",
        (
            "Compare the costs with and without the hydrogen storage side by side in "
            "a chart. Keep my network as it is.",
        ),
        without_storage,
        tags=("rare",),
    ),
    Request(
        "zones-by-price",
        ("Colour the zones on the map by the power price",),
        zones_by_price,
        tags=("rare",),
    ),
    Request(
        "only-electricity",
        ("Draw only the electricity grid, without the hydrogen",),
        only_electricity,
        tags=("rare",),
    ),
    Request(
        "dark-and-folded",
        ("Make it dark and fold the panel on the left",),
        dark_and_folded,
        tags=("rare",),
    ),
    Request(
        "short-report",
        ("Write a short report on what this costs and what drives the power price",),
        short_report,
        tags=("rare",),
    ),
]
