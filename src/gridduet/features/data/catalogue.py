"""The published data that the app knows, and where its downloads are.

A version never changes, so its checksum is known. To take a new version, change the
version, the addresses, the sizes and the checksums of its files together. Most are from
the mirror of PyPSA-Eur, whose `data/versions.csv` lists what there is.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from gridduet.core.downloads import Remote, cache
from gridduet.core.grid import ActionError
from gridduet.core.recipe import DataSource, PartName

MIRROR = "https://data.pypsa.org/workflows/eur"
DatasetName = Literal["demand", "power_plants", "costs"]


@dataclass(frozen=True)
class Dataset:
    id: DatasetName
    name: str
    description: str
    version: str
    licence: str
    """As the publisher says it."""
    licence_note: str | None
    """What the user should know about it before the download."""
    link: str
    """A page about it, with its authors."""
    files: dict[str, Remote]

    @property
    def folder(self) -> Path:
        return cache("data") / self.id / self.version

    @property
    def paths(self) -> dict[Path, Remote]:
        return {self.folder / name: remote for name, remote in self.files.items()}

    @property
    def size(self) -> int:
        return sum(remote.size for remote in self.files.values())

    @property
    def is_downloaded(self) -> bool:
        return all(path.is_file() for path in self.paths)

    @property
    def source(self) -> DataSource:
        return {
            "dataset": self.id,
            "name": self.name,
            "version": self.version,
            "licence": self.licence,
            "link": self.link,
        }


COSTS = {
    2020: (294284, "3cd01c9b2d01dd0e7613d70ae4f82ab9bafa7b983cdb69bf7afbee484c27fecb"),
    2025: (294350, "081ce61a92e2503c74bc5296b4f5c3a3f4ad753457d4a831c7b609abd3b33a43"),
    2030: (294316, "676e7e2a79ae2e0bc142449ea674d26a806c1d8b723582dcde9f9db1b40063d6"),
    2035: (294368, "b93740e88eb8003620ad82030c19cc8af5bbfb412cd9d7cdcfcd1dd3eefea2bd"),
    2040: (294331, "bfb998930108797a59af5ec41fde09fd74ec8a14885aa3ad0ddb740d8df97129"),
    2045: (294349, "3956e198b8b4c5dd6432cc66de3d3bddae3d093513aaf295a8f37314fdf0493b"),
    2050: (294255, "ba5748f42635641dd4d66ce576540bef03f5307a1a22187ae7a38a56b69642c0"),
}

DATASETS: dict[str, Dataset] = {
    each.id: each
    for each in (
        Dataset(
            "demand",
            "Electricity demand of ENTSO-E",
            "Hourly demand of 36 European countries from 2015 to 2025. Some have gaps, "
            "and the United Kingdom ends in 2021.",
            "2026-02-02",
            "unknown",
            "PyPSA-Eur lists its licence as unknown. Look at the terms of the ENTSO-E "
            "Transparency Platform before you publish something with it.",
            "https://transparency.entsoe.eu/",
            {
                "demand.csv": Remote(
                    f"{MIRROR}/entsoe_electricity_demand/2026-02-02/"
                    "electricity_demand_entsoe_raw.csv",
                    28816465,
                    "a5baf1553dfd9b829df1c2f95e94dac291fa1d86134cf4f3f0cd6e957fc6d128",
                )
            },
        ),
        Dataset(
            "power_plants",
            "Power plants of powerplantmatching",
            "Power plants and storage in 36 European countries, with their place, "
            "capacity, technology and years. Small solar plants are not complete.",
            "0.9.1",
            "CC-BY-4.0",
            None,
            "https://github.com/PyPSA/powerplantmatching",
            {
                "powerplants.csv": Remote(
                    f"{MIRROR}/powerplants/0.9.1/powerplants.csv",
                    39779419,
                    "ceccce02edd33813216a264fe6c8e3281ce2249435a259c1b1a1b729ce4f3d78",
                )
            },
        ),
        Dataset(
            "costs",
            "Technology data of PyPSA",
            "Investment, running costs, efficiency and lifetime of technologies, "
            "from 2020 to 2050 in steps of 5 years.",
            "v0.16.0",
            "CC-BY-4.0",
            None,
            "https://github.com/PyPSA/technology-data",
            {
                f"costs_{year}.csv": Remote(
                    f"{MIRROR}/costs/v0.16.0/costs_{year}.csv", size, checksum
                )
                for year, (size, checksum) in COSTS.items()
            },
        ),
    )
}


def require(name: PartName) -> Dataset:
    """Nothing is downloaded while the network changes, so it has to be there."""
    dataset = DATASETS[name]
    if not dataset.is_downloaded:
        raise ActionError(
            f"'{dataset.name}' is not downloaded yet. Use download_dataset first."
        )
    return dataset
