"""The steps of a recipe. Each fills a network with one dataset.

They change the network and return what they have created. They also say what the user
should know, because much of it looks right even if it is not.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, get_args

import numpy as np
import pandas as pd
import pypsa
from scipy.spatial import cKDTree

from gridduet.core import grid, groups, parts, settings, technology
from gridduet.core.catalogue import ComponentType
from gridduet.core.grid import ActionError, NewComponent
from gridduet.core.recipe import (
    AUTOMATIC,
    CostOptions,
    DemandOptions,
    Placed,
    PlantOptions,
    Technology,
)
from gridduet.features.data import tables

WEATHER = {"onwind": "wind", "offwind": "wind", "solar": "sun", "ror": "water"}
"""The carriers that need a profile, and the picture of generators that have a like one.
It only serves to suggest one."""
STORES = ("PHS", "battery")
MOST_NAMES = 5


@dataclass
class Done:
    created: dict[ComponentType, list[str]] = field(default_factory=dict)
    changed: int = 0
    capacities: dict[str, float] = field(default_factory=dict)
    """In MW, for each carrier of the new plants."""
    notes: list[str] = field(default_factory=list)


def few(names: Iterable[Any]) -> str:
    texts = [str(name) for name in names]
    more = len(texts) - MOST_NAMES
    return ", ".join(texts[:MOST_NAMES]) + (f" and {more} more" if more > 0 else "")


def simple(n: pypsa.Network) -> pypsa.Network:
    """The first scenario. The places and carriers are the same in all."""
    return parts.one_scenario(n, n.scenarios[0]) if n.has_scenarios else n


def country_labels(n: pypsa.Network, column: str) -> pd.Series | None:
    """What a column or group says about each bus, or None without any label."""
    if column not in n.buses.columns and column not in groups.custom(n):
        return None
    labels = groups.belongs(n, "Bus", column)
    return labels if len(labels) else None


def places(n: pypsa.Network, options: Placed) -> pd.Series:
    """The code of the country of each bus that the options are about.

    `n` has one scenario. Buses inside of composites are no places for something else.
    """
    static = groups.outside_composites(n.buses)
    buses = static.index[static.carrier == options.bus_carrier]
    if buses.empty:
        known = few(groups.energy_carriers(n).unique())
        raise ActionError(
            f"There is no bus with the energy carrier '{options.bus_carrier}'. "
            f"Choose `bus_carrier` from {known or 'those of the buses'}."
        )
    wanted = [require_country(name) for name in options.countries or ()]
    labels = country_labels(n, options.country_by)
    if labels is None:
        if len(wanted) != 1:
            raise ActionError(
                f"The buses have no column '{options.country_by}'. Give their country "
                "a column or a group, or give one country in `countries` for all."
            )
        return pd.Series(wanted[0], index=buses)
    found = labels.reindex(buses).dropna().map(lambda x: tables.code_of(str(x)))
    found = found.dropna()
    if wanted:
        missing = [code for code in wanted if code not in set(found)]
        if missing:
            raise ActionError(
                f"No bus has the country {few(missing)} as its '{options.country_by}'."
            )
        found = found[found.isin(wanted)]
    if found.empty:
        raise ActionError(
            f"'{options.country_by}' has no European country, such as DE or Germany."
        )
    return found


def require_country(name: str) -> str:
    code = tables.code_of(name)
    if code is None:
        raise ActionError(f"The data has no country '{name}'. Use a code such as DE.")
    return code


def new_names(n: pypsa.Network, type_: ComponentType, wanted: list[str]) -> list[str]:
    """The user may have some of these names already."""
    taken = set(grid.names(n, type_))
    found = []
    for name in wanted:
        number, free = 2, name
        while free in taken:
            number, free = number + 1, f"{name} {number}"
        taken.add(free)
        found.append(free)
    return found


# Demand -------------------------------------------------------------------------------


def add_demand(n: pypsa.Network, options: DemandOptions) -> Done:
    one, done = simple(n), Done()
    at = places(one, options)
    if (options.shares is not None) != (options.split == "shares"):
        raise ActionError("Give `shares` with the split `shares`, and only there.")
    series = {code: demand_of(n, code, options) * options.scale for code in at.unique()}
    note_weekdays(n, options.year, done)
    there = one.loads[one.loads.bus.isin(at.index) & one.loads.active]
    if options.split == "loads":
        own = groups.outside_composites(there)
        give_to_loads(n, own, at, series, done)
        there = there.drop(own.index)
        note_others("loads", there.index, done)
        return done
    weights = pd.Series(1.0, index=at.index)
    if options.shares is not None:
        given = pd.Series(options.shares, dtype=float)
        unknown = given.index.difference(at.index)
        if len(unknown):
            raise ActionError(f"`shares` has no fitting bus {few(unknown)}.")
        weights = given[given > 0]
    empty = [code for code in series if code not in set(at[weights.index])]
    if empty:
        raise ActionError(f"No bus in {few(empty)} has a share of the demand.")
    shares = weights / weights.groupby(at[weights.index]).transform("sum")
    names = new_names(n, "Load", [f"{bus} demand" for bus in shares.index])
    grid.create(
        n,
        "Load",
        [
            NewComponent(
                name, {"bus": bus, "p_set": (series[at[bus]] * share).tolist()}
            )
            for name, bus, share in zip(names, shares.index, shares, strict=True)
        ],
    )
    done.created["Load"] = names
    note_others("loads", there.index, done)
    return done


def note_others(what: str, names: pd.Index, done: Done) -> None:
    if len(names):
        done.notes.append(
            f"These buses have other {what}, which stay and count as well: "
            f"{few(names)}."
        )


def give_to_loads(
    n: pypsa.Network,
    there: pd.DataFrame,
    at: pd.Series,
    series: dict[str, np.ndarray],
    done: Done,
) -> None:
    scenarios = list(n.scenarios) if n.has_scenarios else [None]
    each = pd.DataFrame(
        {
            scenario: (
                -(
                    n if scenario is None else parts.one_scenario(n, scenario)
                ).get_switchable_as_dense("Load", "p_set")[there.index]
                * there.sign
            ).mean()
            for scenario in scenarios
        }
    )
    weights = n.scenario_weightings.weight if n.has_scenarios else pd.Series([1.0])
    means = (each * weights.to_numpy()).sum(axis=1)
    means = means[means > 0]
    codes = there.bus[means.index].map(at)
    empty = [code for code in series if code not in set(codes)]
    if empty:
        raise ActionError(
            f"There is no load with a demand in {few(empty)}. Use the split `equal`, "
            "or `shares` with how much each bus gets."
        )
    shares = means / means.groupby(codes).transform("sum")
    # What makes one scenario different from another stays.
    factors = each.loc[means.index].div(means, axis=0)
    is_same = np.allclose(factors, 1)
    for scenario in [None] if is_same else scenarios:
        own = shares if is_same else shares * factors[scenario]
        values = {
            name: {"p_set": (series[code] * share * -sign).tolist()}
            for name, code, share, sign in zip(
                own.index, codes, own, there.sign[own.index], strict=True
            )
        }
        grid.set_values(n, "Load", values, scenario)
    done.changed = len(shares)
    if not is_same:
        done.notes.append(
            "The scenarios still differ as before. Their weighted mean is the demand "
            "of the data."
        )


def demand_of(n: pypsa.Network, code: str, options: DemandOptions) -> np.ndarray:
    """MW in each snapshot, from the same date and hour of another year."""
    times = settings.times(n)
    if not isinstance(times, pd.DatetimeIndex):
        raise ActionError("The snapshots are no times, so they have no demand.")
    table = tables.demand()
    years = np.unique(tables.years_of(table))
    if code not in table or options.year not in years:
        raise ActionError(
            f"There is no demand of {code} in {options.year}. The data has "
            f"{years[0]} to {years[-1]}, and not each country."
        )
    hours = table[code].to_numpy()[tables.years_of(table) == options.year]
    first = tables.hour_positions(times, options.year)
    each = np.arange(hours_each(n, times))
    found = hours[(first[:, None] + each) % len(hours)].mean(axis=1)
    if missing := int(np.isnan(found).sum()):
        summary = tables.demand_years()
        complete = summary[(summary.country == code) & (summary.missing == 0)].year
        raise ActionError(
            f"The demand of {code} in {options.year} has no value for {missing} "
            f"snapshots. Complete years are {few(complete[::-1]) or 'missing'}."
        )
    if n.has_periods:
        found = pd.Series(found, index=times)[n.snapshots.get_level_values(1)]
    return np.asarray(found).round(3)


def hours_each(n: pypsa.Network, times: pd.DatetimeIndex) -> int:
    """How many hours a snapshot stands for, if all are equally far apart.

    Otherwise, as with typical days or single hours that only stand for themselves,
    each takes the value of its hour.
    """
    steps = np.unique(np.diff(times.to_numpy()))
    if len(steps) != 1:
        return 1
    hours = int(steps[0] // np.timedelta64(1, "h"))
    is_whole = np.allclose(n.snapshot_weightings.generators, hours)
    return max(1, hours) if hours <= 24 or is_whole else 1


def note_weekdays(n: pypsa.Network, year: int, done: Done) -> None:
    first = settings.times(n)[0]
    there = pd.Timestamp(year, 1, 1) + pd.Timedelta(
        hours=int(tables.hour_positions(pd.DatetimeIndex([first]), year)[0])
    )
    if there.weekday() != first.weekday():
        done.notes.append(
            f"{first:%d %B %Y} is a {first:%A}, but in {year} it was a {there:%A}. "
            "So weekends are at other dates."
        )


# Power plants -------------------------------------------------------------------------


def unit_vectors(x: Any, y: Any) -> np.ndarray:
    """Places on a globe, where the nearest in a straight line is the nearest."""
    lon, lat = np.radians(np.asarray(x, float)), np.radians(np.asarray(y, float))
    return np.column_stack(
        [np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)]
    )


def with_coordinates(n: pypsa.Network, at: pd.Series) -> pd.Series:
    place = n.buses.loc[at.index, ["x", "y"]].astype(float)
    is_known = place.x.between(-180, 180) & place.y.between(-90, 90)
    is_known &= (place != 0).any(axis=1)
    return at[is_known]


def add_power_plants(n: pypsa.Network, options: PlantOptions) -> Done:
    """One generator or store for each technology at a bus. Plants go to the nearest bus
    of their country."""
    one, done = simple(n), Done()
    at = places(one, options)
    located = with_coordinates(one, at)
    lost = set(at) - set(located)
    if lost:
        raise ActionError(f"No bus in {few(sorted(lost))} has coordinates in degrees.")
    others = one.generators.index[one.generators.bus.isin(at.index)]
    note_others("generators", others, done)
    table = tables.plants(options.year)
    table = table[table.country.isin(set(located))]
    if options.technologies:
        if unknown := [x for x in options.technologies if x not in tables.KINDS]:
            raise ActionError(
                f"There is no technology {few(unknown)}. Choose from "
                f"{', '.join(tables.KINDS)}."
            )
        table = table[table.carrier.isin(options.technologies)]
    profiles = {k: v for k, v in (options.profiles or {}).items() if v}
    for source in profiles.values():
        require_profile(one, source)
    table = leave_out(one, table, profiles, done)
    if table.empty:
        raise ActionError(" ".join(["No power plant fits.", *done.notes]))

    table = table.assign(bus="")
    for code, rows in table.groupby("country").groups.items():
        buses = located.index[located == code]
        tree = cKDTree(unit_vectors(*(one.buses.loc[buses, c] for c in ("x", "y"))))
        _, nearest = tree.query(unit_vectors(table.x[rows], table.y[rows]))
        table.loc[rows, "bus"] = buses[nearest].to_numpy()
    sums = table.groupby(["bus", "carrier"], sort=True)[["capacity", "energy"]].sum()
    done.capacities = {
        str(k): round(float(v), 1)
        for k, v in table.groupby("carrier").capacity.sum().items()
    }
    add_carriers(n, list(done.capacities), done)
    is_store = sums.index.get_level_values("carrier").isin(STORES)
    create_generators(n, sums[~is_store], profiles, done)
    create_stores(n, sums[is_store], done)
    if n.has_periods:
        done.notes.append(
            "The new plants run in all investment periods, also after they would close."
        )
    return done


def leave_out(
    n: pypsa.Network, table: pd.DataFrame, profiles: dict[Any, str], done: Done
) -> pd.DataFrame:
    """Without what would run at full power all the time, or has no carrier."""
    found = table.groupby("carrier").capacity.sum()
    for carrier in WEATHER:
        if carrier in found and carrier not in profiles:
            fitting = candidates(n)[carrier]
            hint = (
                f"It can have the one of '{fitting[0]}'."
                if fitting
                else "Add a generator with a series for p_max_pu first."
            )
            done.notes.append(
                f"Left out {found[carrier]:,.0f} MW of {carrier}, because it needs a "
                f"profile. {hint}"
            )
            table = table[table.carrier != carrier]
    if "hydro" in found:
        done.notes.append(
            f"Left out {found['hydro']:,.0f} MW of hydro with a reservoir, because the "
            "data does not say how much water flows in."
        )
        table = table[table.carrier != "hydro"]
    other = table.carrier.isna()
    if other.any():
        done.notes.append(
            f"Left out {table.capacity[other].sum():,.0f} MW of other kinds: "
            f"{few(table.fuel[other].unique())}."
        )
    return table[~other]


def candidates(n: pypsa.Network, without: Iterable[str] = ()) -> dict[str, list[str]]:
    """Generators with a profile that fits each carrier. `n` has one scenario."""
    varying = n.generators_t.p_max_pu.columns.difference(list(without), sort=False)
    table = n.generators.carrier.reindex(varying)
    pictures = {c: technology.find(c, "picture") for c in table.unique()}
    fitting = {
        carrier: [str(x) for x in varying if pictures[table[x]] == picture]
        for carrier, picture in WEATHER.items()
    }
    # One of the same carrier fits best.
    return {
        carrier: sorted(names, key=lambda x, c=carrier: table[x] != c)  # type: ignore[misc]
        for carrier, names in fitting.items()
    }


def require_profile(n: pypsa.Network, source: str) -> None:
    grid.require(n, "Generator", source)
    if source not in n.generators_t.p_max_pu:
        raise ActionError(f"Generator '{source}' has no `p_max_pu` over time.")


def add_carriers(n: pypsa.Network, wanted: list[str], done: Done) -> None:
    missing = [name for name in wanted if name not in grid.names(n, "Carrier")]
    grid.create(n, "Carrier", [NewComponent(name, {}) for name in missing])
    done.created["Carrier"] = missing


def create_generators(
    n: pypsa.Network, sums: pd.DataFrame, profiles: dict[Any, str], done: Done
) -> None:
    if sums.empty:
        return
    names = new_names(
        n, "Generator", [f"{bus} {carrier}" for bus, carrier in sums.index]
    )
    new = [
        NewComponent(
            name,
            {"bus": bus, "carrier": carrier, "p_nom": round(float(capacity), 3)},
        )
        for name, (bus, carrier), capacity in zip(
            names, sums.index, sums.capacity, strict=True
        )
    ]
    grid.create(n, "Generator", new)
    done.created["Generator"] = names
    with_profile = {
        each.name: profiles[each.values["carrier"]]
        for each in new
        if each.values["carrier"] in profiles
    }
    for scenario in n.scenarios if n.has_scenarios and with_profile else [None]:
        part = n if scenario is None else parts.one_scenario(n, scenario)
        known = {
            source: part.get_switchable_as_dense("Generator", "p_max_pu")[
                source
            ].tolist()
            for source in set(with_profile.values())
        }
        values = {k: {"p_max_pu": known[v]} for k, v in with_profile.items()}
        grid.set_values(n, "Generator", values, scenario)


def create_stores(n: pypsa.Network, sums: pd.DataFrame, done: Done) -> None:
    if sums.empty:
        return
    names = new_names(n, "Store", [f"{bus} {carrier}" for bus, carrier in sums.index])
    grid.create(
        n,
        "Store",
        [
            NewComponent(
                name,
                {
                    "bus": bus,
                    "carrier": carrier,
                    "e_nom": round(float(energy), 3),
                    "max_hours": round(float(energy / capacity), 4),
                    "e_cyclic": True,
                },
            )
            for name, (bus, carrier), capacity, energy in zip(
                names, sums.index, sums.capacity, sums.energy, strict=True
            )
        ],
    )
    done.created["Store"] = names


# Costs --------------------------------------------------------------------------------

FUEL = {
    "OCGT": "gas",
    "CCGT": "gas",
    "central gas CHP": "gas",
    "central solid biomass CHP": "solid biomass",
}
"""Technologies whose fuel has rows of its own."""
RENEWABLE = {"solid biomass"}
"""What its CO2 was taken from the air."""
CLEAN = {*WEATHER, "solar-utility", "solar-rooftop", "hydro", "nuclear", "biomass"}


def usable() -> list[str]:
    return [str(name) for name in get_args(Technology)]


@dataclass
class Numbers:
    """What a year of the cost data says, by technology and parameter."""

    table: pd.Series
    discount_rate: float
    years: float = 1.0
    """How long the network is. PyPSA wants the investment for this time."""

    def get(self, name: str, parameter: str, default: float = 0.0) -> float:
        return float(self.table.get((name, parameter), default))

    def annuity(self, name: str) -> float:
        """For each kW or kWh in this time, without what its operation costs."""
        years, rate = self.get(name, "lifetime", 25.0), self.discount_rate
        factor = 1 / years if rate == 0 else rate / (1 - (1 + rate) ** -years)
        return self.years * factor * self.get(name, "investment")

    def fixed(self, name: str) -> float:
        return self.years * self.get(name, "FOM") / 100 * self.get(name, "investment")


def set_costs(
    n: pypsa.Network,
    options: CostOptions,
    only: dict[ComponentType, list[str]] | None = None,
) -> Done:
    """Give generators and stores the costs of their technology.

    With `only`, it is repeated for these new plants, and some carriers may be gone.
    """
    table = tables.costs(options.year)
    numbers = Numbers(
        table.set_index(["technology", "parameter"]).value,
        options.discount_rate,
        float(np.mean(n.nyears)),
    )
    one, done = simple(n), Done()
    given = options.technologies or {}
    units = groups.outside_composites(one.generators)
    storage = groups.outside_composites(one.stores)
    if only is not None:
        units = units[units.index.isin(only.get("Generator", []))]
        storage = storage[storage.index.isin(only.get("Store", []))]
    carriers = pd.unique(pd.concat([units.carrier, storage.carrier]))
    unknown = [name for name in given if name not in set(carriers)]
    if unknown and only is None:
        raise ActionError(f"No generator or store has the carrier {few(unknown)}.")
    chosen: dict[str, str | None] = {**AUTOMATIC, **given}
    generators: dict[str, dict[str, Any]] = {}
    stores: dict[str, dict[str, Any]] = {}
    emissions: dict[str, dict[str, Any]] = {}
    with_emissions = one.carriers.index
    if only is not None:
        # What the user has set stays.
        with_emissions = with_emissions[one.carriers.co2_emissions == 0]
    misfits: list[str] = []
    for name, carrier in units.carrier.items():
        tech = chosen.get(carrier)
        if tech is None:
            continue
        if tech in STORES:
            if carrier in given:
                raise ActionError(
                    f"'{tech}' is a storage, but '{name}' is a generator."
                )
            misfits.append(str(name))
            continue
        generators[str(name)] = generator_costs(numbers, tech)
        fuel = FUEL.get(tech, tech)
        is_clean = fuel in RENEWABLE or tech in CLEAN
        intensity = 0.0 if is_clean else numbers.get(fuel, "CO2 intensity")
        if (intensity or is_clean) and carrier in with_emissions:
            emissions[carrier] = {"co2_emissions": intensity}
    for name, row in storage.iterrows():
        tech = chosen.get(row.carrier)
        if tech is None:
            continue
        if tech not in STORES:
            if row.carrier in given:
                raise ActionError(f"'{tech}' is no storage, but '{name}' is a store.")
            misfits.append(str(name))
            continue
        if not row.max_hours > 0:
            misfits.append(str(name))
            continue
        stores[str(name)] = store_costs(numbers, tech, float(row.max_hours))
    if not generators and not stores and only is None:
        raise ActionError(
            "No generator or store has a carrier that the costs know. Say in "
            f"`technologies` what they are: {few(carriers) or 'there are none yet'}."
        )
    grid.set_values(n, "Generator", generators)
    grid.set_values(n, "Store", stores)
    grid.set_values(n, "Carrier", emissions)
    done.changed = len(generators) + len(stores) if only is None else 0
    if misfits:
        done.notes.append(
            f"No costs for {few(misfits)}, whose carrier or `max_hours` does not fit."
        )
    left = [name for name in carriers if name and name not in chosen]
    if left:
        done.notes.append(f"No costs for {few(left)}. Say what they are if they fit.")
    year = table.currency_year[table.parameter == "investment"].max()
    done.notes.append(f"The costs are in euros of {year:.0f}.")
    if not np.allclose(n.nyears, 1, atol=0.01):
        done.notes.append(
            f"The snapshots stand for {numbers.years:.3g} years, so investment and "
            "fixed costs are for that time. Set the costs again if you change the "
            "snapshots or their weights."
        )
    return done


def generator_costs(numbers: Numbers, tech: str) -> dict[str, Any]:
    efficiency = numbers.get(tech, "efficiency", 1.0)
    fuel = numbers.get(FUEL.get(tech, tech), "fuel")
    return {
        **investment(1000 * numbers.annuity(tech), 1000 * numbers.fixed(tech)),
        "marginal_cost": round(numbers.get(tech, "VOM") + fuel / efficiency, 4),
        "efficiency": efficiency,
    }


def investment(annuity: float, fixed: float) -> dict[str, Any]:
    # The annuity is known, and PyPSA would prefer the overnight cost to it. The
    # lifetime stays as it is, because it decides in which periods something exists.
    return {
        "capital_cost": round(annuity, 4),
        "fom_cost": round(fixed, 4),
        "overnight_cost": None,
    }


def store_costs(numbers: Numbers, tech: str, hours: float) -> dict[str, Any]:
    """For each MWh. The power is a part of it that depends on the hours."""
    power = "battery inverter" if tech == "battery" else tech
    annuity, fixed = numbers.annuity(power) / hours, numbers.fixed(power) / hours
    if tech == "battery":
        annuity += numbers.annuity("battery storage")
        fixed += numbers.fixed("battery storage")
    one_way = round(numbers.get(power, "efficiency", 1.0) ** 0.5, 4)
    return {
        **investment(1000 * annuity, 1000 * fixed),
        "efficiency_store": one_way,
        "efficiency_dispatch": one_way,
    }
