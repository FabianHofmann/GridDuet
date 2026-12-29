"""The main results of each run of a sensitivity, to put them side by side."""

import math
from collections.abc import Sequence
from typing import Any, Literal, TypedDict, cast

import pypsa

from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import Amount, Json, to_json
from gridduet.core.runs import OUTCOMES
from gridduet.core.sweep import (
    Setup,
    SweepInfo,
    SweepRun,
    technology,
    unit_of_emissions,
)
from gridduet.features.results.statistics import statistics

CO2 = "co2_emissions"
"""The one that PyPSA knows by itself."""


class RunNumbers(SweepRun):
    """All amounts are null without a solution."""

    total_cost: Amount
    price: Amount
    """The mean, of the energy carrier `price_of`."""
    shadow_price: Amount
    """Only for a limit: what one unit less costs, or one more of a minimum."""
    capacity: Amount
    """Of `technology`."""
    emissions: Amount
    """What counts for the limit `emissions_of`."""


class Technology(TypedDict):
    type: ComponentType
    carrier: str
    label: str
    unit: str


class Sensitivity(SweepInfo):
    results: list[RunNumbers]
    """The runs with their main numbers, in the shown scenario and period."""
    price_of: str | None
    price_unit: str
    tighter: Literal["less", "more"] | None
    """Which way the limit gets tighter. Null if no limit was varied."""
    technology: Technology | None
    """The one that was varied, or else the one whose capacity changes most."""
    emissions_of: str | None
    """A limit of the network on emissions, if it is not the one that was varied. One on
    CO2 comes before others."""
    emissions_label: str
    """What it counts, such as CO2."""
    emissions_unit: str
    """Empty for what PyPSA does not know."""


def table(n: pypsa.Network) -> Any:
    """The limits, in the first of several scenarios."""
    limits = n.global_constraints
    return limits.xs(n.scenarios[0], level="scenario") if n.has_scenarios else limits


def shadow_price(n: pypsa.Network, name: str) -> Amount:
    """How much the total cost rises if the limit is tighter by one unit."""
    limits = n.global_constraints
    if n.has_scenarios:
        limits = limits.xs(name, level="name")
    values = limits.mu if n.has_scenarios else limits.loc[[name], "mu"]
    if values.isna().all():
        return None
    # PyPSA has a minus where a larger limit makes the network cheaper.
    value = float(values.sum())
    is_minimum = table(n).sense[name] == ">="
    return to_json((value if is_minimum else -value) + 0.0)


def used_of(n: pypsa.Network, name: str) -> Amount:
    kept = cast(Json, n.meta).get(OUTCOMES)
    for outcome in kept if isinstance(kept, list) else []:
        if outcome.get("name") == name and outcome.get("key") is None:
            return cast(Amount, outcome.get("used"))
    return None


def label_of(attribute: str) -> str:
    """What a limit counts, in short."""
    if attribute == CO2:
        return "CO2"
    return attribute.removesuffix("_emissions").replace("_", " ")


def number(value: Any) -> float:
    is_number = isinstance(value, int | float) and math.isfinite(value)
    return float(value) if is_number else 0.0


def most_changing(rows: Sequence[Json]) -> tuple[str, str] | None:
    """The technology whose capacity differs most between the runs."""
    amounts: dict[tuple[str, str, str], list[float]] = {}
    for i, carriers in enumerate(rows):
        for row in carriers["carriers"]:
            if row["type"] in {"Line", "Transformer"} or row["capacity_unit"] is None:
                continue
            key = (row["type"], row["carrier"], row["capacity_unit"])
            amounts.setdefault(key, [0.0] * len(rows))[i] = number(row["capacity"])
    spans = {key: max(found) - min(found) for key, found in amounts.items()}
    # A storage in MWh would always seem to change most.
    power = {key: span for key, span in spans.items() if key[2] == "MW"} or spans
    if not power:
        return None
    best = max(power, key=lambda key: power[key])
    return best[:2] if power[best] > 1e-6 * max(map(abs, amounts[best])) else None


def sensitivity(
    info: SweepInfo,
    setup: Setup,
    solved: dict[str, tuple[pypsa.Network, pypsa.Network]],
    colors: pypsa.Network,
    period: int | None,
) -> Sensitivity:
    """`solved` has the results of each run, as a whole and in the shown part, which is
    that of `period`."""
    found = {name: statistics(n, colors, None) for name, (_, n) in solved.items()}
    first = next(iter(solved.values()), None)
    whole = None if first is None else first[0]
    varied, other, tighter = None, None, None
    counts, each_unit = "", ""
    is_limit = setup.type == "GlobalConstraint"
    if whole is not None:
        limits = table(whole)
        names = list(limits.index) if setup.names is None else setup.names
        if is_limit and setup.attribute == "constant" and len(names) == 1:
            varied = names[0]
            tighter = "more" if limits.sense[varied] == ">=" else "less"
        if varied is None:
            is_known = limits.type == "primary_energy"
            if whole.has_periods:
                # A limit of all periods does not fit to the costs of one, either.
                is_known &= limits.investment_period == period
            found_limits = limits[is_known]
            is_co2 = found_limits.carrier_attribute == CO2
            order = [*found_limits.index[is_co2], *found_limits.index[~is_co2]]
            other = next((str(name) for name in order), None)
            if other is not None:
                counts = str(limits.carrier_attribute[other])
                each_unit = unit_of_emissions(whole, counts)
    key: tuple[str, str] | None = None
    if whole is not None and not is_limit and CATALOGUE[setup.type].capacity:
        carrier = technology(whole, setup)
        key = None if carrier is None else (setup.type, carrier)
    key = key or most_changing(list(found.values()))
    kinds = [each["prices"][0] for each in found.values() if each["prices"]]
    kind = kinds[0] if kinds else None
    rows: list[RunNumbers] = []
    shown: Technology | None = None
    for run in info["runs"]:
        numbers = found.get(run["name"])
        row: Json = dict.fromkeys(
            ("total_cost", "price", "shadow_price", "capacity", "emissions")
        )
        if numbers is not None:
            n = solved[run["name"]][0]
            row["total_cost"] = numbers["total_cost"]
            row["price"] = next(
                (
                    price["price"]
                    for price in numbers["prices"]
                    if kind and price["bus_carrier"] == kind["bus_carrier"]
                ),
                None,
            )
            if varied is not None:
                row["shadow_price"] = shadow_price(n, varied)
            if other is not None:
                row["emissions"] = used_of(n, other)
            for each in numbers["carriers"]:
                if key == (each["type"], each["carrier"]):
                    row["capacity"] = each["capacity"]
                    shown = {
                        "type": each["type"],
                        "carrier": each["carrier"],
                        "label": each["label"],
                        "unit": each["capacity_unit"] or "",
                    }
        rows.append(cast(RunNumbers, {**run, **row}))
    return {
        **info,
        "results": rows,
        "price_of": kind["bus_carrier"] if kind else None,
        "price_unit": kind["unit"] if kind else "MWh",
        "tighter": tighter,  # type: ignore[typeddict-item]
        "technology": shown,
        "emissions_of": other,
        "emissions_label": label_of(counts),
        "emissions_unit": each_unit,
    }
