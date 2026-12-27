"""Published networks to start with.

Each source is a file that does not change any more, so its checksum is known. Some are
one file of a large ZIP archive. `start` says where it is in there, so that only this
part of the archive is downloaded.

To add one, open it in the GUI first. The checksum is that of the unpacked file. Start
the name with what tells it from others, because the list of open networks is narrow.
"""

from dataclasses import dataclass
from typing import Literal

import pypsa

Kind = Literal["Europe", "Germany", "Carbon management in Europe", "Small"]

PYPSA = "https://data.pypsa.org/networks/examples"
ZENODO = "https://zenodo.org/records"
FIGSHARE = "https://ndownloader.figshare.com/files"
CARBON_PAPER = "https://doi.org/10.1038/s41560-025-01752-6"
CARBON_DATA = "https://doi.org/10.6084/m9.figshare.24923028.v1"
ARIADNE = f"{ZENODO}/15096970/files/ariadne-szenarienreport-pypsa-de-final.zip"
TYNDP = f"{ZENODO}/20303009/files/results-0.7.1.zip"


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    kind: Kind
    description: str
    url: str
    size: int
    """Bytes to download."""
    sha256: str
    source: str
    """A page about it, with its authors."""
    has_results: bool = False
    start: int | None = None
    """The first byte of its compressed data in a ZIP archive."""


def carbon(id_: str, name: str, what: str, file: int, size: int, sha: str) -> Preset:
    return Preset(
        id_,
        name,
        "Carbon management in Europe",
        f"{what} Net-zero Europe with all sectors, 90 regions, and a full year in "
        "3-hourly steps. From the paper in Nature Energy.",
        f"{FIGSHARE}/{file}",
        size,
        sha,
        CARBON_DATA,
        has_results=True,
    )


PRESETS = {
    preset.id: preset
    for preset in [
        Preset(
            "europe_bidding_zones",
            "European bidding zones",
            "Europe",
            "The power system of 2024 in two weeks of little wind and sun in November, "
            "hourly. From PyPSA-Eur.",
            f"{PYPSA}/latest/europe_bidding_zones.nc",
            8414342,
            "2ca641cd95fdf2d48938242732db03aed18e9d5b8aea211824531d96f4b51d65",
            "https://docs.pypsa.org/latest/api/other/api-examples/",
        ),
        Preset(
            "british_isles_grid",
            "British Isles grid",
            "Europe",
            "The high-voltage grid of Great Britain and Ireland in four stormy days of "
            "January 2024, hourly. Full lines keep Scottish wind from the south. From "
            "PyPSA-Eur.",
            f"{PYPSA}/latest/british_isles_grid.nc",
            2712835,
            "b5f3bf2aa821116615efe8ef0c1c48ee07138675cc80853117b413c02afeeaa5",
            "https://docs.pypsa.org/latest/api/other/api-examples/",
        ),
        Preset(
            "pypsa_eur_electricity",
            "PyPSA-Eur, electricity",
            "Europe",
            "The European power system in 37 regions, with a CO2 limit and new wind, "
            "solar, storage and grid to build. A full year in 3-hourly steps.",
            f"{ZENODO}/7646728/files/networks.zip",
            4194540,
            "12ff8b6c081377d1e765baf7d4a691b76132454f7fe7255246e715e56a03d3ff",
            f"{ZENODO}/7646728",
            start=1303494242,
        ),
        Preset(
            "pypsa_eur_sectors",
            "PyPSA-Eur, all sectors",
            "Europe",
            "Power, heat, transport and industry of Europe in 50 regions for 2050. "
            "Only 24 moments stand for the year, so it is for a first look and not for "
            "conclusions.",
            "https://data.pypsa.org/networks/pypsa-app/v1/eur-validation-run.nc",
            9538221,
            "9c7b25b3bcd3eb1228a9f1d3640b9ea79218a71f2b2e9e8d9c2b8718c9db5a7d",
            "https://github.com/PyPSA/pypsa-eur",
            has_results=True,
        ),
        Preset(
            "open_tyndp_2030",
            "Open-TYNDP, 2030",
            "Europe",
            "National Trends, a scenario of the European grid operators, for 2030. "
            "Power and hydrogen, hourly for the weather of 2009. Preliminary results.",
            TYNDP,
            384570577,
            "fd80c0968abe42d2f39da2f88bc7dff76e9326ee5c37946dbf9791197aa92fed",
            f"{ZENODO}/20303009",
            has_results=True,
            start=406402530,
        ),
        Preset(
            "open_tyndp_2040",
            "Open-TYNDP, 2040",
            "Europe",
            "National Trends, a scenario of the European grid operators, for 2040. "
            "Power and hydrogen, hourly for the weather of 2009. Preliminary results.",
            TYNDP,
            399368431,
            "16aa72ef4e613bf2400eabbc418f4c6fcf379625d48babf590a8a32374d11887",
            f"{ZENODO}/20303009",
            has_results=True,
            start=7033989,
        ),
        Preset(
            "scigrid_de",
            "SciGRID, German grid",
            "Germany",
            "The high-voltage grid of Germany with 585 buses, on one day of 2011, "
            "hourly.",
            f"{PYPSA}/v1.4.0/scigrid_de.nc",
            1527668,
            "284850c8e922414f9da69ffda0623431148e0c28a3380ba370e4135ac5236500",
            "https://docs.pypsa.org/latest/api/other/api-examples/",
        ),
        Preset(
            "pypsa_de_2030",
            "PyPSA-DE, 2030",
            "Germany",
            "Germany on its way to climate neutrality in 2045, with all sectors and "
            "its neighbours. The Ariadne scenario Technologiemix, a full year in "
            "3-hourly steps.",
            ARIADNE,
            691573146,
            "75b1c1a2994fd477bdf9d690f94e25d487f81dcb1a736941fa810379ed6179e9",
            f"{ZENODO}/15096970",
            has_results=True,
            start=13420002012,
        ),
        Preset(
            "pypsa_de_2045",
            "PyPSA-DE, 2045",
            "Germany",
            "Climate-neutral Germany, with all sectors and its neighbours. The Ariadne "
            "scenario Technologiemix, a full year in 3-hourly steps.",
            ARIADNE,
            686058199,
            "3ea39cfe8947f367b44b78a43b6090271328a4bf92c3f499cdcf7728718571ae",
            f"{ZENODO}/15096970",
            has_results=True,
            start=15476420151,
        ),
        Preset(
            "carbon_management_3_weeks",
            "H2 and CO2 networks, three weeks",
            "Carbon management in Europe",
            "The scenario with H2 and CO2 networks below, but only three weeks of May. "
            "Much smaller, and good for trying things out.",
            f"{PYPSA}/v1.4.0/carbon_management.nc",
            38336808,
            "b284528b8e32f30446bf2a781031a736c1f149f6782f04b7b1099ba43a71a49f",
            CARBON_PAPER,
            has_results=True,
        ),
        carbon(
            "carbon_management_hybrid",
            "H2 and CO2 networks",
            "Both networks can be built.",
            49100986,
            723861000,
            "f4d0ab991fbb12e963889d816404bcb1578cc1a8830ffe82b9ba688d4781d119",
        ),
        carbon(
            "carbon_management_co2_grid",
            "CO2 network only",
            "Only a CO2 network can be built.",
            49100971,
            693478323,
            "c2d9656cb3dc73808ef3a8580f6f0c1ebcdd20b9f3dca9010de31e9e9c27b1a6",
        ),
        carbon(
            "carbon_management_h2_grid",
            "H2 network only",
            "Only an H2 network can be built.",
            49100974,
            696154696,
            "423924fe8ab028f4c952f79584c4d1a14fd0b9975ce6e2f08e4b8453dd43d858",
        ),
        carbon(
            "carbon_management_baseline",
            "No H2 or CO2 network",
            "Neither H2 nor CO2 moves between regions.",
            49100968,
            665769936,
            "0327995bfcd185ceb9babfeca917da861f49d0a6bd8d39291b91130f80b5c035",
        ),
        Preset(
            "model_energy",
            "Constant power from wind and sun",
            "Small",
            "Wind, solar, batteries and hydrogen at one place meet a constant demand, "
            "as on model.energy. A full year in 3-hourly steps.",
            f"{PYPSA}/v1.4.0/model_energy.nc",
            156878,
            "674adb561bdde880e712995f5dcf4f75b93abc5de367453c3368629e715aa70f",
            "https://model.energy",
        ),
        Preset(
            "stochastic_network",
            "Three futures",
            "Small",
            "Capacities that are best on average for three scenarios. A full year in "
            "3-hourly steps.",
            f"{PYPSA}/v1.4.0/stochastic_network.nc",
            123049,
            "d86a83ef05ec782f5e1c870486220c30b13ce28f456877876e845a270bf126fb",
            "https://docs.pypsa.org/latest/api/other/api-examples/",
        ),
        Preset(
            "pypsa_earth_nigeria",
            "PyPSA-Earth, Nigeria and Benin",
            "Small",
            "The power system of both countries with new plants and storage to build. "
            "The tutorial of PyPSA-Earth, with 36 moments of one week.",
            f"{ZENODO}/7265586/files/networks.zip",
            78832,
            "4c50ee8e4790a4c7a578af2ab6b0658483dd43860c439dcdb922f699d41e941e",
            f"{ZENODO}/7265586",
            has_results=True,
            start=159,
        ),
    ]
}


def place_buses(n: pypsa.Network) -> None:
    """Older versions of PyPSA-Eur place only the buses of the grid.

    The others, such as those of hydrogen, name one of these as their location.
    """
    buses = n.buses
    if n.has_scenarios or "location" not in buses:
        return
    is_placed = (buses["x"] != 0) | (buses["y"] != 0)
    missing = buses.index[~is_placed & buses["location"].isin(buses.index[is_placed])]
    for axis in ("x", "y"):
        places = buses.loc[missing, "location"].map(buses[axis])
        n.buses.loc[missing, axis] = places
