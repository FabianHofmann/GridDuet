"""Read the downloads into clean tables. Each is read once and then stays in memory."""

from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from gridduet.core.grid import ActionError
from gridduet.features.data.catalogue import require

COUNTRIES = {
    "AL": "Albania",
    "AT": "Austria",
    "BA": "Bosnia and Herzegovina",
    "BE": "Belgium",
    "BG": "Bulgaria",
    "CH": "Switzerland",
    "CY": "Cyprus",
    "CZ": "Czechia",
    "DE": "Germany",
    "DK": "Denmark",
    "EE": "Estonia",
    "ES": "Spain",
    "FI": "Finland",
    "FR": "France",
    "GB": "United Kingdom",
    "GR": "Greece",
    "HR": "Croatia",
    "HU": "Hungary",
    "IE": "Ireland",
    "IT": "Italy",
    "LT": "Lithuania",
    "LU": "Luxembourg",
    "LV": "Latvia",
    "MD": "Moldova",
    "ME": "Montenegro",
    "MK": "North Macedonia",
    "NL": "Netherlands",
    "NO": "Norway",
    "PL": "Poland",
    "PT": "Portugal",
    "RO": "Romania",
    "RS": "Serbia",
    "SE": "Sweden",
    "SI": "Slovenia",
    "SK": "Slovakia",
    "UA": "Ukraine",
    "XK": "Kosovo",
}
OTHER_NAMES = {"uk": "GB", "el": "GR", "great britain": "GB", "czech republic": "CZ"}
CODES = (
    {code.lower(): code for code in COUNTRIES}
    | {name.lower(): code for code, name in COUNTRIES.items()}
    | OTHER_NAMES
)


def code_of(country: str) -> str | None:
    """The code of a country, also from its name."""
    return CODES.get(country.strip().lower())


FUELS = {
    "Nuclear": "nuclear",
    "Hard Coal": "coal",
    "Lignite": "lignite",
    "Oil": "oil",
    "Solid Biomass": "biomass",
    "Biogas": "biomass",
    "Waste": "waste",
    "Geothermal": "geothermal",
    "Solar": "solar",
    "Battery": "battery",
}
"""The carriers that plants get, with the names of PyPSA-Eur."""
BY_TECHNOLOGY = {
    "Natural Gas": ({"OCGT": "OCGT", "Combustion Engine": "OCGT"}, "CCGT"),
    "Hydro": ({"Pumped Storage": "PHS", "Reservoir": "hydro"}, "ror"),
    "Wind": ({"Offshore": "offwind"}, "onwind"),
}
"""The same where the technology matters, and what all others of this fuel are."""
KINDS = sorted(
    {*FUELS.values()}
    | {x for known, other in BY_TECHNOLOGY.values() for x in (*known.values(), other)}
    - {"hydro"}
)
"""All of them, but those with a reservoir, which have no data about their water."""
HOURS = {"PHS": (6.0, 1.0, 100.0), "battery": (2.0, 0.25, 12.0)}
"""How long a storage can run at full power if the data does not say it, or says less
than the second or more than the third number."""


@lru_cache(1)
def read_plants(file: Path) -> pd.DataFrame:
    columns = {
        "Name": "name",
        "Country": "country",
        "Fueltype": "fuel",
        "Technology": "technology",
        "Capacity": "capacity",
        "DateIn": "first_year",
        "DateOut": "last_year",
        "lat": "y",
        "lon": "x",
        "StorageCapacity_MWh": "energy",
    }
    table = pd.read_csv(file, usecols=list(columns)).rename(columns=columns)
    table = table[list(columns.values())]
    table["country"] = table.country.map({v: k for k, v in COUNTRIES.items()})
    table["carrier"] = table.fuel.map(FUELS)
    for fuel, (known, other) in BY_TECHNOLOGY.items():
        rows = table.fuel == fuel
        table.loc[rows, "carrier"] = table.technology[rows].map(known).fillna(other)
    for carrier, (usual, least, most) in HOURS.items():
        rows = table.carrier == carrier
        hours = table.energy[rows] / table.capacity[rows]
        hours = hours.where(hours.between(least, most), usual)
        table.loc[rows, "energy"] = hours * table.capacity[rows]
    return table[(table.capacity > 0) & table.country.notna()].reset_index(drop=True)


def plants(year: int | None = None) -> pd.DataFrame:
    """All power plants, or those that run in a year. What is not known is not in the
    way."""
    table = read_plants(require("power_plants").folder / "powerplants.csv")
    if year is None:
        return table
    return table[~(table.first_year > year) & ~(table.last_year < year)]


SHORT_GAP = 3
"""So many hours without a value are filled from those around them."""
LOWEST, HIGHEST = 0.25, 3.0
"""Times the median of the year. What is beyond is an error of the data."""


@lru_cache(1)
def read_demand(file: Path) -> pd.DataFrame:
    """MW in each hour in UTC, with each year complete. Long gaps have no value."""
    table = pd.read_csv(file, index_col=0)
    # Times in the order of the file, all in UTC.
    table.index = pd.to_datetime(table.index, utc=True).tz_localize(None)
    years = years_of(table)
    first, last = f"{min(years)}-01-01", f"{max(years)}-12-31 23:00"
    hours = pd.date_range(first, last, freq="h")
    table = table.reindex(hours).astype(float)
    median = table.groupby(hours.year).transform("median")
    table = table.where((table >= LOWEST * median) & (table <= HIGHEST * median))
    # As in the data of a country, so that no value is filled where there is none.
    return table.apply(fill_short_gaps)


def fill_short_gaps(values: pd.Series) -> pd.Series:
    is_gap = values.isna()
    lengths = is_gap.groupby((~is_gap).cumsum()).transform("sum")
    filled = values.interpolate(limit_area="inside")
    return filled.where(~is_gap | (lengths <= SHORT_GAP))


def demand() -> pd.DataFrame:
    return read_demand(require("demand").folder / "demand.csv")


def years_of(table: pd.DataFrame) -> np.ndarray:
    return pd.DatetimeIndex(table.index).year.to_numpy()


def demand_years() -> pd.DataFrame:
    """Each country and year in one row."""
    return summarize_demand(require("demand").folder / "demand.csv")


@lru_cache(1)
def summarize_demand(file: Path) -> pd.DataFrame:
    table = read_demand(file)
    years = years_of(table)
    groups = table.groupby(years)
    found = pd.DataFrame(
        {
            "energy": groups.sum().stack() / 1e6,
            "peak": groups.max().stack(future_stack=True),
            "missing": table.isna().groupby(years).sum().stack(),
        }
    )
    found = found[found.peak.notna()].rename_axis(["year", "country"]).reset_index()
    return found[["country", "year", "energy", "peak", "missing"]]


@lru_cache(8)
def read_costs(file: Path) -> pd.DataFrame:
    columns = ["technology", "parameter", "value", "unit", "source", "currency_year"]
    return pd.read_csv(file)[columns]


def costs(year: int) -> pd.DataFrame:
    dataset = require("costs")
    name = f"costs_{year}.csv"
    if name not in dataset.files:
        raise ActionError("The costs are for 2020 to 2050 in steps of 5 years.")
    return read_costs(dataset.folder / name)


def hour_positions(times: pd.DatetimeIndex, year: int) -> np.ndarray:
    """Which hour of another year has the same date and hour as each time.

    29 February takes the day before in a year without it.
    """
    start = pd.Timestamp(year, 1, 1)
    day = times.day.to_numpy().copy()
    if not start.is_leap_year:
        day[(times.month == 2) & (times.day == 29)] = 28
    parts = {"year": year, "month": times.month, "day": day, "hour": times.hour}
    dates = pd.to_datetime(pd.DataFrame(parts))
    return ((dates - start) // pd.Timedelta(hours=1)).to_numpy()
