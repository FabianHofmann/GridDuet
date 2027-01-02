"""Download published data, look at it, and fill the network with it."""

import threading
from typing import Annotated, Any, Literal, TypedDict

import pandas as pd
from pydantic import Field

from gridduet.core import downloads, grid, groups, recipe
from gridduet.core.catalogue import ComponentType
from gridduet.core.downloads import Follower
from gridduet.core.grid import ActionError, Json, Value, to_json
from gridduet.core.recipe import (
    CostOptions,
    DataSource,
    DemandOptions,
    PartName,
    PlantOptions,
)
from gridduet.core.registry import action
from gridduet.core.session import Download, Session
from gridduet.features.data import steps, tables
from gridduet.features.data.catalogue import DATASETS, Dataset, DatasetName

MOST_ROWS = 200


class DatasetInfo(TypedDict):
    id: DatasetName
    name: str
    description: str
    version: str
    licence: str
    licence_note: str | None
    """What to know about it before it is downloaded."""
    source: str
    megabytes: float
    is_downloaded: bool


def describe(dataset: Dataset) -> DatasetInfo:
    return {
        "id": dataset.id,
        "name": dataset.name,
        "description": dataset.description,
        "version": dataset.version,
        "licence": dataset.licence,
        "licence_note": dataset.licence_note,
        "source": dataset.link,
        "megabytes": round(dataset.size / 1e6, 1),
        "is_downloaded": dataset.is_downloaded,
    }


@action()
def list_datasets(s: Session) -> list[DatasetInfo]:
    """List the published data that can fill a network: hourly demand, power plants and
    technology costs in Europe. Tell the human about the `licence_note` of what you use.
    """
    return [describe(dataset) for dataset in DATASETS.values()]


def key(dataset: DatasetName) -> str:
    """Its name among the downloads, where the presets are as well."""
    return f"data:{dataset}"


@action(
    summary=lambda s, dataset: f"Download '{DATASETS[dataset].name}'",
    any_network=True,
    uses_web=True,
)
def download_dataset(s: Session, dataset: DatasetName) -> DatasetInfo:
    """Download published data once, for all networks. It changes no network.

    It returns at once. Call get_state with `wait` until `downloads` there does not have
    it any more, or says that it failed.
    """
    found, id_ = DATASETS[dataset], key(dataset)
    known = s.downloads.get(id_)
    is_running = known is not None and known["status"] != "failed"
    if not is_running and not found.is_downloaded:
        stop = downloads.begin(s, id_, found.name, False)
        follower = Follower(
            s, id_, f"Download '{found.name}'", "download_dataset", stop, s.actor
        )
        threading.Thread(target=follow, args=(follower, found), daemon=True).start()
    return describe(found)


def follow(follower: Follower, dataset: Dataset) -> None:
    def finish() -> None:
        downloads.forget(follower.s, follower.id)
        follower.s.record("download_dataset", "done", f"Downloaded '{dataset.name}'")

    try:
        follower.fetch(dataset.paths)
        follower.tell(finish)
    except Exception as error:
        follower.fail(error)


def name_discard(s: Session, dataset: DatasetName) -> str:
    known: Download | None = s.downloads.get(key(dataset))
    what = "Delete"
    if known is not None:
        what = "Forget" if known["status"] == "failed" else "Cancel"
    return f"{what} the download of '{DATASETS[dataset].name}'"


@action(summary=name_discard, any_network=True)
def discard_dataset(s: Session, dataset: DatasetName) -> list[DatasetInfo]:
    """Cancel the download of published data, or free the space that it needs.

    Networks keep what they have got from it.
    """
    if key(dataset) in s.downloads:
        downloads.forget(s, key(dataset))
    else:
        for path in DATASETS[dataset].paths:
            path.unlink(missing_ok=True)
    return list_datasets(s)


# Look at it ---------------------------------------------------------------------------


class DataColumn(TypedDict):
    name: str
    unit: str | None


class DataRows(TypedDict):
    columns: list[DataColumn]
    rows: list[list[Value]]
    total: int
    """How many rows fit, also those that are not here."""


UNITS = {
    "capacity": "MW",
    "peak": "MW",
    "x": "° east",
    "y": "° north",
    "missing": "hours",
}


def load_table(s: Session, dataset: DatasetName, year: int | None, **_: Any) -> None:
    """Reading a file for the first time takes seconds, in which others can go on."""
    if DATASETS[dataset].is_downloaded:
        table_of(dataset, year)


def table_of(dataset: DatasetName, year: int | None) -> pd.DataFrame:
    if dataset == "costs":
        return tables.costs(2030 if year is None else year)
    if dataset == "power_plants":
        return tables.plants(year)
    found = tables.demand_years()
    return found if year is None else found[found.year == year]


@action(wait=load_table)
def read_dataset(
    s: Session,
    dataset: DatasetName,
    year: Annotated[
        int | None,
        Field(
            description="Power plants that run in it, demand of it, or the year of the "
            "costs, by default 2030"
        ),
    ] = None,
    country: Annotated[str | None, Field(description="A code such as DE")] = None,
    search: Annotated[
        str | None, Field(description="Only rows with this text in one of the cells")
    ] = None,
    limit: Annotated[int, Field(ge=1, le=MOST_ROWS)] = 20,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> DataRows:
    """Look at downloaded data, the largest plants first. The demand has one row for
    each country and year, with its TWh and the hours without a value.

    prepare_network puts it into the network, so do not copy numbers from here.
    """
    found = table_of(dataset, year)
    if country is not None:
        if "country" not in found:
            raise ActionError("The costs are the same for all countries.")
        found = found[found.country == steps.require_country(country)]
    if search:
        fits = pd.Series(False, index=found.index)
        for name in found.columns[~found.dtypes.map(pd.api.types.is_numeric_dtype)]:
            fits |= found[name].str.contains(search, case=False, regex=False, na=False)
        found = found[fits]
    if "capacity" in found:
        found = found.sort_values("capacity", ascending=False, kind="stable")
    page = found.iloc[offset : offset + limit]
    units = UNITS | {"energy": "TWh" if dataset == "demand" else "MWh"}
    return {
        "columns": [{"name": str(c), "unit": units.get(str(c))} for c in page.columns],
        "rows": [
            [short(value) for value in row]
            for row in page.itertuples(index=False, name=None)
        ],
        "total": len(found),
    }


def short(value: Any) -> Value:
    found: Value = to_json(value)
    if isinstance(found, float):
        return int(found) if found.is_integer() else float(f"{found:.6g}")
    return found


# Fill the network ---------------------------------------------------------------------


class RecipePart(TypedDict):
    options: Json
    """As prepare_network takes them."""
    source: DataSource
    created: int
    """How many components of it are still there."""


class CountryColumn(TypedDict):
    name: str
    countries: list[str]
    """The codes that the data knows."""


class CarrierCosts(TypedDict):
    carrier: str
    technology: str | None
    """What it is in the cost data if nobody says something else."""


class DataRecipe(TypedDict):
    demand: RecipePart | None
    power_plants: RecipePart | None
    costs: RecipePart | None
    country_columns: list[CountryColumn]
    """The columns and groups of the buses that can be `country_by`."""
    bus_carriers: list[str]
    profiles: dict[str, list[str]]
    """Generators whose profile fits what depends on the weather."""
    carriers: list[CarrierCosts]
    """Those of the generators and stores."""
    technologies: list[str]
    """What a carrier can be in the cost data."""
    kinds: list[str]
    """What `technologies` of the power plants can be."""
    demand_buses: list[str]
    """Those with a load now."""


@action(tell=lambda s, answer: {k: v for k, v in answer.items() if k != "demand_buses"})
def get_data_recipe(s: Session) -> DataRecipe:
    """Get how published data has filled this network, with its sources, and what
    prepare_network can choose from here."""
    n = s.inputs
    saved = recipe.read(s.network)

    def part(name: PartName) -> RecipePart | None:
        found = saved.get(name)
        if found is None:
            return None
        created = recipe.existing(s.network, found)
        return {
            "options": found["options"],
            "source": found["source"],
            "created": sum(len(x) for t, x in created.items() if t != "Carrier"),
        }

    columns: list[CountryColumn] = []
    for name in dict.fromkeys([*groups.text_columns(n, "Bus"), *groups.custom(n)]):
        labels = steps.country_labels(n, name)
        codes = {
            code
            for label in (() if labels is None else labels.unique())
            if (code := tables.code_of(str(label)))
        }
        if codes:
            columns.append({"name": name, "countries": sorted(codes)})
    plants = saved.get("power_plants")
    # These make room for the new ones, so they cannot give their profile.
    own = plants["created"].get("Generator", []) if plants else []
    units = [groups.outside_composites(x) for x in (n.generators, n.stores)]
    carriers = pd.unique(pd.concat([x.carrier for x in units]))
    return {
        "demand": part("demand"),
        "power_plants": part("power_plants"),
        "costs": part("costs"),
        "country_columns": columns,
        "bus_carriers": [str(x) for x in groups.energy_carriers(n).unique()],
        "profiles": {k: v[:20] for k, v in steps.candidates(n, own).items()},
        "carriers": [
            {"carrier": str(x), "technology": recipe.AUTOMATIC.get(str(x))}
            for x in carriers
            if x
        ],
        "technologies": steps.usable(),
        "kinds": tables.KINDS,
        "demand_buses": [str(x) for x in n.loads.bus.unique()],
    }


class Prepared(TypedDict):
    created: dict[ComponentType, int]
    changed: int
    """How many components that were there have new values."""
    removed: int
    """How many of the last time made room for the new ones."""
    megawatts: dict[str, float]
    """The capacity of the new plants, by carrier."""
    notes: list[str]
    """Tell them to the human."""


Given = dict[PartName, DemandOptions | PlantOptions | CostOptions]


def given_parts(
    demand: DemandOptions | None,
    power_plants: PlantOptions | None,
    costs: CostOptions | None,
) -> Given:
    found = {"demand": demand, "power_plants": power_plants, "costs": costs}
    return {name: found[name] for name in recipe.PARTS if found[name] is not None}  # type: ignore[misc]


def name_prepare(
    s: Session,
    demand: DemandOptions | None = None,
    power_plants: PlantOptions | None = None,
    costs: CostOptions | None = None,
    remove: list[PartName] | None = None,
) -> str:
    parts = given_parts(demand, power_plants, costs)
    texts = [recipe.in_words(k, v.model_dump()) for k, v in parts.items()]
    found = [f"Fill the network with {' and '.join(texts)}"] if texts else []
    if remove:
        found.append(f"Remove the {' and '.join(recipe.NAMES[x] for x in remove)}")
    return ". ".join(found) or "Prepare the network"


def load_tables(
    s: Session,
    demand: DemandOptions | None = None,
    power_plants: PlantOptions | None = None,
    costs: CostOptions | None = None,
    **_: Any,
) -> None:
    wanted: list[tuple[DatasetName, int | None]] = []
    if demand:
        wanted.append(("demand", None))
    if power_plants:
        wanted.append(("power_plants", None))
    if costs:
        wanted.append(("costs", costs.year))
    elif power_plants and (known := recipe.read(s.network).get("costs")):
        # They run again for the new plants.
        wanted.append(("costs", known["options"]["year"]))
    for dataset, year in wanted:
        load_table(s, dataset, year)


def confirm_removal(
    s: Session,
    demand: DemandOptions | None = None,
    power_plants: PlantOptions | None = None,
    costs: CostOptions | None = None,
    remove: list[PartName] | None = None,
) -> str | None:
    """Running a part again deletes as well, with what the human has changed since."""
    if s.actor == "human":
        return None
    saved = recipe.read(s.network)
    if any(part not in saved for part in remove or ()):
        return None  # The action refuses it.
    gone: list[PartName] = [*(remove or ()), *given_parts(demand, power_plants, costs)]
    counts = {
        part: sum(len(x) for x in recipe.existing(s.network, saved[part]).values())
        for part in gone
        if part in saved
    }
    if not sum(counts.values()) and not remove:
        return None
    names = " and ".join(recipe.NAMES[part] for part in counts)
    return (
        f"Delete {sum(counts.values())} components that the recipe for {names} has "
        "created" + ("." if remove else ", to make room for the new ones.")
    )


@action(
    summary=name_prepare,
    edits_network=True,
    confirm=confirm_removal,
    wait=load_tables,
)
def prepare_network(
    s: Session,
    demand: DemandOptions | None = None,
    power_plants: PlantOptions | None = None,
    costs: CostOptions | None = None,
    remove: Annotated[
        list[Literal["demand", "power_plants", "costs"]] | None,
        Field(description="Delete what these parts have created, and forget them"),
    ] = None,
) -> Prepared:
    """Fill a network that has buses with published data: hourly demand, existing power
    plants at the nearest bus, and costs of technologies.

    The data needs to be there, see download_dataset. Give only the parts that should
    run. A part that has run before replaces what it has created then, so give all of
    its options again, see get_data_recipe. Without a preview of your changes, the human
    must confirm this. New plants get the costs of the recipe by themselves. The network
    keeps the recipe with its sources. Read the `notes`.
    """
    n = s.network
    parts = given_parts(demand, power_plants, costs)
    if not parts and not remove:
        raise ActionError("Give `demand`, `power_plants`, `costs` or `remove`.")
    if both := [name for name in remove or () if name in parts]:
        raise ActionError(f"Give {both[0]} either options or in `remove`.")
    saved = recipe.read(n)
    if absent := [name for name in remove or () if name not in saved]:
        raise ActionError(f"There is no recipe for the {recipe.NAMES[absent[0]]}.")
    if "power_plants" in parts and "costs" in set(saved) - set(parts) - set(
        remove or ()
    ):
        parts["costs"] = CostOptions.model_validate(saved["costs"]["options"])

    answer: Prepared = {
        "created": {},
        "changed": 0,
        "removed": 0,
        "megawatts": {},
        "notes": [],
    }
    # In the order in which the parts depend on each other, which is that of PARTS.
    parts = {name: parts[name] for name in recipe.PARTS if name in parts}
    carriers: set[str] = set()
    with groups.following_buses(n):
        for name in (*(remove or ()), *parts):
            if (old := saved.pop(name, None)) is None:
                continue
            for type_, names in recipe.existing(n, old).items():
                if type_ == "Carrier":
                    carriers.update(names)
                elif names:
                    n.remove(type_, names)
                    answer["removed"] += len(names)
        for name, options in parts.items():
            # Repeated costs are not for what the user may have changed since.
            plants = saved.get("power_plants")
            is_repeated = name == "costs" and costs is None and plants is not None
            done = run(s, options, plants["created"] if is_repeated else None)  # type: ignore[index]
            saved[name] = {
                "options": options.model_dump(mode="json"),
                "created": done.created,
                "source": DATASETS[name].source,
            }
            for type_, names in done.created.items():
                if names and type_ != "Carrier":
                    answer["created"][type_] = len(names)
            answer["changed"] += done.changed
            answer["megawatts"] |= done.capacities
            answer["notes"] += done.notes
    keep_carriers(s, saved, carriers)
    if "power_plants" in parts and "costs" not in parts:
        answer["notes"].append(
            "The new plants have no costs yet. Set the costs as well."
        )
    recipe.write(n, {name: saved[name] for name in recipe.PARTS if name in saved})
    return answer


def run(
    s: Session,
    options: DemandOptions | PlantOptions | CostOptions,
    only: dict[ComponentType, list[str]] | None,
) -> steps.Done:
    if isinstance(options, DemandOptions):
        return steps.add_demand(s.network, options)
    if isinstance(options, PlantOptions):
        return steps.add_power_plants(s.network, options)
    done = steps.set_costs(s.network, options, only)
    currency = s.document.notes.get("currency")
    if currency not in (None, "EUR", "€"):
        done.notes.append(f"But this network has its costs in {currency}.")
    return done


def keep_carriers(s: Session, saved: recipe.Recipe, before: set[str]) -> None:
    """Carriers of the last time stay the recipe's if it uses them again. Others go,
    unless something else has them."""
    used = {name for name in before if grid.count_users(s.network, [name])}
    plants = saved.get("power_plants")
    if plants is not None:
        now = plants["created"].get("Carrier", [])
        plants["created"]["Carrier"] = [*now, *sorted(used - set(now))]
    if gone := sorted(before - used):
        s.network.remove("Carrier", gone)
