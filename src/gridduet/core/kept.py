"""The runs of a sensitivity or a workflow in the file of their network.

They are in groups of the NetCDF file. PyPSA reads only what is outside of them, so the
file is still that of the network. What a run has in common with the network or with an
earlier run, such as the time series of the inputs, is in the file only once.
"""

import gc
import json
from dataclasses import asdict
from hashlib import blake2b
from pathlib import Path
from typing import Literal, Self

import netCDF4
import numpy as np
import pypsa
import xarray as xr
from pydantic import BaseModel, ValidationError, model_validator

from gridduet.core import parts
from gridduet.core import workflow as flows
from gridduet.core.batch import Batch, OneRun
from gridduet.core.grid import ActionError, Json
from gridduet.core.runs import Step
from gridduet.core.sweep import Setup, Sweep
from gridduet.core.workflow import WorkflowRuns

GROUP = "gridduet_runs"
ABOUT = "about"
VERSION = 1


class KeptRun(BaseModel):
    name: str
    status: Literal["solved", "failed", "cancelled"]
    message: str
    solved_at: str | None = None
    variables: dict[str, str] = {}
    """Where each one is: the name of a group, or empty for the network itself."""
    coordinates: list[str] = []


class About(BaseModel):
    """All of a batch but its networks."""

    version: Literal[1] = 1
    title: str
    now: str | None
    run_key: str | None = None
    """Of the run `now`. The network in the file has its results if it has the same."""
    outdated: bool
    """The network has other inputs than the one that was run."""
    origin: str
    setup: Setup | None = None
    """Only of a sensitivity, like the unit."""
    unit: str = ""
    stages: list[Json] = []
    """Only of a workflow."""
    runs: list[KeptRun]

    @model_validator(mode="after")
    def fits(self) -> Self:
        names = [run.name for run in self.runs]
        what = self.stages if self.setup is None else self.setup.values
        if not names or len(what) != len(names) or len(set(names)) != len(names):
            raise ValueError("the runs do not fit to what was run")
        if self.now is not None and self.now not in names:
            raise ValueError(f"there is no run '{self.now}'")
        for run in self.runs:
            known = {"snapshots", *run.coordinates} <= set(run.variables)
            if run.status == "solved" and not known:
                raise ValueError(f"the results of the run '{run.name}' are missing")
        return self


class Kept:
    """The runs from a file. `batch` makes them those of an open network."""

    def __init__(self, about: About, solved: dict[str, pypsa.Network]) -> None:
        self.about, self.solved = about, solved

    def batch(self, id_: int, state_id: int) -> Batch:
        about = self.about
        runs = [
            OneRun(
                run.name,
                Step(run.name, run.status, run.message),
                self.solved.get(run.name),
                run.solved_at,
            )
            for run in about.runs
        ]
        common = {
            "id": id_,
            "title": about.title,
            "state_id": state_id,
            "runs": runs,
            "now": about.now,
            "run_key": about.run_key,
            "origin": about.origin,
        }
        if about.setup is not None:
            return Sweep(**common, setup=about.setup, unit=about.unit)  # type: ignore[arg-type]
        return WorkflowRuns(**common, stages=about.stages, options={})  # type: ignore[arg-type]


def describe(batch: Batch, outdated: bool) -> About:
    """What is still to come when the file is written has not run in it."""
    about = About.model_construct(
        title=batch.title,
        now=batch.now,
        run_key=batch.run_key,
        outdated=outdated,
        origin=batch.results_key,
        setup=Setup(**asdict(batch.setup)) if isinstance(batch, Sweep) else None,
        unit=batch.unit if isinstance(batch, Sweep) else "",
        stages=batch.stages if isinstance(batch, WorkflowRuns) else [],
        runs=[
            KeptRun.model_construct(
                name=run.name,
                status="cancelled",
                message="Not run.",
                solved_at=run.solved_at,
                variables={},
            )
            if run.step.status in {"waiting", "running"}
            else KeptRun.model_construct(
                name=run.name,
                status=run.step.status,
                message=run.step.message,
                solved_at=run.solved_at,
                variables={},
            )
            for run in batch.runs
        ],
    )
    return about.model_copy(deep=True)


def digest(variable: xr.Variable) -> str:
    """The same for the same content."""
    values = np.asarray(variable.values)
    found = blake2b(repr((variable.dims, values.shape, values.dtype.str)).encode())
    if values.dtype.kind == "O":
        found.update(json.dumps(values.tolist(), default=str).encode())
    else:
        found.update(np.ascontiguousarray(values).tobytes())
    return found.hexdigest()


def write(
    file: Path, network: xr.Dataset, about: About, solved: dict[str, pypsa.Network]
) -> None:
    """Add the runs to the file that has the network already."""
    places = {(str(k), digest(v)): "" for k, v in network.variables.items()}
    for i, run in enumerate(about.runs):
        if run.name not in solved:
            continue
        with parts.FILES:
            data = solved[run.name].export_to_netcdf()
            own = str(i)
            for key, variable in data.variables.items():
                name = str(key)
                run.variables[name] = places.setdefault((name, digest(variable)), own)
            run.coordinates = [str(name) for name in data.coords]
            others = [name for name, place in run.variables.items() if place != own]
            left = data.drop_vars(others)
            left.to_netcdf(file, mode="a", group=f"{GROUP}/{own}")
    with parts.FILES, netCDF4.Dataset(file, "a") as root:
        # As a variable, because an attribute cannot have more than 64 kB everywhere.
        group = root.createGroup(GROUP)
        group.createVariable(ABOUT, str)[...] = about.model_dump_json()


def read(file: Path) -> Kept | None:
    """The runs in a file, if there are any. Raises an OSError if they are damaged."""
    with parts.FILES:
        problem = None
        try:
            return _read(file)
        except ValidationError as error:
            problem = error.errors()[0]["msg"]
        except Exception as error:
            problem = str(error) or type(error).__name__
        # See `parts.load`.
        gc.collect()
    raise OSError(problem)


def _read(file: Path) -> Kept | None:
    # Everything comes through this one handle. NetCDF crashes the whole process if a
    # file with texts is opened again while it is still open.
    with netCDF4.Dataset(file) as root:
        if GROUP not in root.groups:
            return None
        found = json.loads(str(root.groups[GROUP].variables[ABOUT][...]))
        if found.get("version") != VERSION:
            raise ActionError("another version of GridDuet has written them")
        about = About.model_validate(found)
        if about.setup is None:
            for stage in about.stages:
                flows.as_input(stage)
            flows.recipe(about.stages)
        opened: dict[str, xr.Dataset] = {}
        solved = {}
        for i, run in enumerate(about.runs):
            if run.status == "solved":
                for place in {str(i), *run.variables.values()} - set(opened):
                    opened[place] = _open(root, place)
                solved[run.name] = _network(run, opened, opened[str(i)].attrs)
    return Kept(about, solved)


def _open(root: netCDF4.Dataset, place: str) -> xr.Dataset:
    """One group of the file. It reads each variable once, when it is needed."""
    where = root[f"{GROUP}/{int(place)}"] if place else root
    # xarray needs much memory for strings, see `_open_netcdf` in PyPSA.
    strings = {
        name: (variable.dimensions, variable[:])
        for name, variable in where.variables.items()
        if variable.dtype is str
    }
    store = xr.backends.NetCDF4DataStore(where)
    return xr.open_dataset(store, drop_variables=strings).assign(strings)


def _network(
    run: KeptRun, opened: dict[str, xr.Dataset], attributes: Json
) -> pypsa.Network:
    found = {k: opened[place].variables[k] for k, place in run.variables.items()}
    coordinates = {name: found.pop(name) for name in run.coordinates}
    n = pypsa.Network()
    n.import_from_netcdf(xr.Dataset(found, coordinates, attributes))
    return parts.complete_all(n)
