"""What a statistic counts: which components, cases and sides, after the filters."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import cast

import pandas as pd

from gridduet.core.grid import ActionError
from gridduet.core.groups import COMPOSITE, KIND
from gridduet.core.parts import Dimension
from gridduet.core.refs import Shown
from gridduet.core.technology import ELECTRICITY
from gridduet.features.results import carriers, units
from gridduet.features.results.cases import DIMENSIONS, Comparison
from gridduet.features.results.facts import (
    GRID,
    ORIGIN,
    Facts,
    Rows,
    component_of,
    covered,
    first_port,
)
from gridduet.features.results.metrics import (
    BY_COMPOSITE,
    CROSSING,
    METRICS,
    MetricInfo,
    adds_up_over_periods,
)

Where = dict[str, list[str]]
EXCEPT = "not "
"""Before the name of a group in a filter: all but these."""
COMPOSITES = {COMPOSITE: "Composite", KIND: "Composite type"}
"""Groups in which each composite is one element."""


def groupings(networks: Sequence[Rows]) -> dict[str, str]:
    """What rows can be grouped by, with a label. All networks must know the region."""
    regions = [
        region
        for region in (*networks[0].regions, *networks[0].labels)
        if all(region in known.rows for known in networks[1:])
    ]
    has_composites = any((known.rows.composite != "").any() for known in networks)
    return {
        "carrier": "Technology",
        "type": "Component type",
        "bus_carrier": "Energy carrier",
        **{region: region.replace("_", " ").capitalize() for region in regions},
        **({ORIGIN: "New or existing"} if has_origins(networks) else {}),
        "bus": "Bus",
        "name": "Component",
        **(COMPOSITES if has_composites else {}),
    }


def has_origins(networks: Sequence[Rows]) -> bool:
    """Whether all know what the run has built. A group of the user can have the same
    name, and counts instead."""
    return all(
        ORIGIN in known.rows and ORIGIN not in {*known.regions, *known.labels}
        for known in networks
    )


def table(known: Rows) -> pd.DataFrame:
    """The rows with the carriers that the user sees."""
    return known.rows.assign(carrier=known.shown_carrier)


def check(networks: Sequence[Rows], *keys: str | None) -> None:
    names = groupings(networks)
    for key in keys:
        if key is not None and key.removeprefix(EXCEPT) not in names:
            raise ActionError(
                f"Cannot group by '{key}'. Choose from {list(names)}. Results get a "
                "new group when it is applied, or with the next optimization if they "
                "are outdated."
            )


def by_composite(metric: str, rows: pd.DataFrame, *keys: str | None) -> pd.DataFrame:
    """Only composites, each as one element, if the rows are grouped by them."""
    if not COMPOSITES.keys() & set(keys):
        return rows
    if metric not in BY_COMPOSITE:
        raise ActionError(
            f"The parts of a composite have no common '{metric}'. Group by name."
        )
    return rows[rows.composite != ""]


def passing(rows: pd.DataFrame, where: Where) -> pd.Series:
    """Which rows pass the filters."""
    mask = pd.Series(True, index=rows.index)
    for key, values in where.items():
        found = rows[key.removeprefix(EXCEPT)].isin(values)
        mask &= ~found if key.startswith(EXCEPT) else found
    return mask


def pick(
    known: Rows,
    info: MetricInfo,
    where: Where | None,
    chosen: list[Shown] | None,
    *keys: str | None,
) -> pd.DataFrame:
    """The rows of a metric that pass the filters.

    A component with one value only, such as a cost, counts once, at the first of its
    buses that passes. With `composite` or `composite_type` as a group or filter, each
    composite is one element here, too. So a line that connects it to the network brings
    what the composite supplies.
    """
    where = where or {}
    is_limit = info.types == ("GlobalConstraint",)
    rows = known.limits if is_limit else table(known)
    refs = [(ref.type, ref.name) for ref in chosen or []]
    composites = [ref.name for ref in chosen or [] if ref.type == "Composite"]
    as_one = (
        bool(COMPOSITES.keys() & {*keys, *(key.removeprefix(EXCEPT) for key in where)})
        and info.values in CROSSING
    )
    if info.types is not None:
        rows = rows[rows.type.isin(info.types)]
    else:
        named = where.get("type", [])
        hidden = rows.type.isin([t for t in info.without if t not in named])
        names = component_of(rows)
        hidden &= ~names.isin(refs) | names.isin(between_chosen_buses(rows, chosen))
        hidden &= ~rows.composite.isin(composites)
        if as_one:
            hidden &= ~rows.crosses
        rows = rows[~hidden & ~rows.type.isin(("Bus", *info.never))]
    mask = passing(rows, where)
    if as_one:
        mask &= rows.crosses | (rows.composite == "")
    if chosen is not None:
        mask &= covered(rows, chosen, whole=info.values not in CROSSING)
    rows = rows[mask]
    if info.at_buses:
        return with_input(known, info, rows)
    rows = rows[~component_of(rows).duplicated()]
    if info.by_end:
        return with_input(known, info, rows)
    # The value itself is known for the first port.
    port_of = {type_: first_port(known.n, type_) for type_ in rows.type.unique()}
    ports = [port_of[type_] for type_ in rows.type]
    index = pd.MultiIndex.from_arrays(
        [rows.type, rows["name"], ports], names=rows.index.names
    )
    return with_input(known, info, rows.set_axis(index))


def with_input(known: Rows, info: MetricInfo, rows: pd.DataFrame) -> pd.DataFrame:
    """Many components do not have such an input, and are not behind a mark either."""
    if info.source == "results":
        return rows
    return rows[getattr(known, info.values).reindex(rows.index).notna()]


def between_chosen_buses(
    rows: pd.DataFrame, chosen: list[Shown] | None
) -> pd.MultiIndex:
    """Components with all of their buses in a selection, as in an energy carrier.

    The buses alone and with all that is attached to them must show the same.
    """
    names = component_of(rows)
    buses = [ref.name for ref in chosen or [] if ref.type == "Bus"]
    kinds = [ref.name for ref in chosen or [] if ref.type == "Carrier"]
    is_outside = ~(rows.bus.isin(buses) | rows.bus_carrier.isin(kinds))
    return cast(pd.MultiIndex, names.difference(names[is_outside]))


def resolve(metric: str, where: Where | None, chosen: list[Shown] | None) -> MetricInfo:
    """The metric as the filter needs it.

    For one kind of bus, capacities are those that reach it: for hydrogen, what an
    electrolysis gives and not what it takes. PyPSA does the same. For a selection, a
    component still counts only once, at the first of its buses that is in there.
    """
    info = METRICS[metric]
    ends = {
        "capacity": ("capacity_at_ports", "capacity_by_end"),
        "installed_capacity": ("installed_at_ports", "installed_by_end"),
        "expansion_limit": ("limit_at_ports", "limit_by_end"),
    }
    if metric not in ends:
        return info
    at_ports, by_end = ends[metric]
    if len((where or {}).get("bus_carrier", [])) == 1:
        return replace(info, values=at_ports, at_buses=True)
    if chosen is not None:
        return replace(info, values=by_end, by_end=True)
    return info


@dataclass(frozen=True)
class Counted:
    """The rows of a metric that can be added up, and what they count."""

    rows: list[pd.DataFrame]
    """Those of each network."""
    amount: str
    others: list[str]
    """What the rows that were left out count."""
    kinds: list[str]
    """The energy carriers of the rows, if these are amounts of energy."""
    is_one_energy: bool
    """Whether their prices have a common mean. All kinds of electricity do."""


def counted(info: MetricInfo, picked: list[tuple[Rows, pd.DataFrame]]) -> Counted:
    """Leave out what has another unit, such as tonnes among MWh.

    Money can be added up anyway. A share, such as the capacity in use, has no unit.
    All networks count the same, so that they can be compared.
    """
    tables = [rows for _, rows in picked]
    if units.adapt(info.unit, "") == info.unit:
        return Counted(tables, units.ENERGY, [], [], True)
    amounts, used = [], []
    for known, rows in picked:
        values = getattr(known, info.values).reindex(rows.index)
        table = known.limits if info.types == ("GlobalConstraint",) else known.rows
        amounts.append(table.unit.reindex(rows.index).fillna(units.ENERGY))
        used.append(amounts[-1][values.notna() & (values != 0)])
    everything = pd.concat(used)
    amount = units.preferred(everything if len(everything) else pd.concat(amounts))
    if info.types == ("GlobalConstraint",) and "t" in set(everything):
        # Most ask for the price of carbon. A selected limit shows any other one.
        amount = "t"
    others = sorted(set(everything) - {amount})
    kinds: list[str] = []
    energies = set()
    # Prices of power and heat have the same unit, but their mean says nothing.
    if info.theme == "Energy" or info.types == ("Bus",):
        shown = {
            kind
            for rows, each in zip(tables, used, strict=True)
            for kind in rows.bus_carrier.reindex(each.index[each == amount])
        }
        n = picked[0][0].n
        kinds = [carriers.label(n, "", kind) for kind in sorted(shown)]
        energies = {"ac" if x.lower() in ELECTRICITY else x for x in shown}
    kept = [rows[a == amount] for rows, a in zip(tables, amounts, strict=True)]
    return Counted(kept, amount, others, kinds, len(energies) < 2)


def require_cases(
    info: MetricInfo, compared: Comparison, *keys: str | None, over_time: bool = False
) -> Comparison:
    """Leave out the sum of all periods where it means nothing, or say so."""
    for key in keys:
        if key in DIMENSIONS and not any(compared.keys(cast(Dimension, key))):
            raise ActionError(f"There are no {key}s.")
    if adds_up_over_periods(info) and not over_time:
        return compared.say_left_out()
    left = compared.without_total()
    if not left.cases:
        raise ActionError(
            "The sum of all periods has no values over time. Choose some `periods`."
            if over_time
            else f"{info.label} does not add up over the periods. Compare them instead."
        )
    return left.say_left_out()


def passes_on(rows: pd.DataFrame, marks: pd.Series) -> pd.Series:
    """Lines and transformers with both ends in the same mark of a chart.

    What they take at one end comes out at the other, so they neither supply nor
    withdraw anything there, except for what they lose.
    """
    ends = pd.DataFrame({"type": rows.type, "name": rows["name"], "mark": marks})
    return rows.type.isin(GRID) & ends.duplicated(keep=False)


def by_side(known: Rows, rows: pd.DataFrame, marks: pd.Series) -> pd.DataFrame:
    """What each row supplies, and what it withdraws as a negative number."""
    facts = cast(Facts, known)
    flows = pd.DataFrame(
        {
            "supply": facts.supply.reindex(rows.index),
            "withdrawal": -facts.withdrawal.reindex(rows.index),
        }
    )
    passing = passes_on(rows, marks)
    if passing.any():
        balance = facts.balance.reindex(rows.index)[passing]
        # Each of both ends has half of the loss.
        lost = balance.groupby([rows.type[passing], rows["name"][passing]])
        half = lost.transform("sum") / 2
        flows.loc[passing, "supply"] = half.clip(lower=0)
        flows.loc[passing, "withdrawal"] = half.clip(upper=0)
    return flows
