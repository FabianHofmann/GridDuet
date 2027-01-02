"""How a network was filled with published data, so that it can be done again.

A recipe has up to three parts. Each keeps its options, what it has created and where
the data is from. It is in the meta data of the network, so it is saved with it, and
undo takes it back together with the components.
"""

from typing import Annotated, Any, Literal, TypedDict

import pypsa
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from gridduet.core import grid, groups
from gridduet.core.catalogue import ComponentType

META = "gridduet_recipe"
PartName = Literal["demand", "power_plants", "costs"]
PARTS: tuple[PartName, ...] = ("demand", "power_plants", "costs")
"""In the order in which they run, because the costs are for the plants, too."""
NAMES: dict[PartName, str] = {
    "demand": "demand",
    "power_plants": "power plants",
    "costs": "costs",
}

CostYear = Literal[2020, 2025, 2030, 2035, 2040, 2045, 2050]
Technology = Literal[
    "onwind",
    "offwind",
    "solar",
    "solar-utility",
    "solar-rooftop",
    "ror",
    "hydro",
    "OCGT",
    "CCGT",
    "central gas CHP",
    "coal",
    "lignite",
    "nuclear",
    "oil",
    "biomass",
    "central solid biomass CHP",
    "waste CHP",
    "PHS",
    "battery",
]
"""Those of the cost data that fit a generator or a store for electricity."""


class RecipeOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Placed(RecipeOptions):
    """What is put at the buses of countries."""

    countries: Annotated[
        list[str] | None,
        Field(
            min_length=1,
            description="Codes such as DE, by default all that the buses have",
        ),
    ] = None
    country_by: Annotated[
        str,
        Field(
            description="Column or group of the buses with their country. Without it, "
            "all buses belong to the only one of `countries`"
        ),
    ] = "country"
    bus_carrier: Annotated[
        str, Field(description="Only at buses with this energy carrier")
    ] = "AC"


class DemandOptions(Placed):
    year: Annotated[int, Field(description="Whose hours to take, such as 2019")] = 2019
    split: Annotated[
        Literal["loads", "equal", "shares"],
        Field(
            description="`loads` gives the demand to the loads that are there, in "
            "proportion to their mean now. The others add a load at each bus"
        ),
    ] = "loads"
    shares: Annotated[
        dict[str, Annotated[float, Field(ge=0, allow_inf_nan=False)]] | None,
        Field(
            description="With `shares`: how much each bus gets, such as its "
            "population. Only their proportion within a country counts"
        ),
    ] = None
    scale: Annotated[
        float,
        Field(gt=0, allow_inf_nan=False, description="Factor for a future demand"),
    ] = 1.0


class PlantOptions(Placed):
    year: Annotated[
        int, Field(description="Those that run in this year, as far as it is known")
    ] = 2025
    technologies: Annotated[
        list[str] | None,
        Field(
            min_length=1,
            description="Only these, such as CCGT, by default all. See read_dataset",
        ),
    ] = None
    profiles: Annotated[
        dict[Literal["onwind", "offwind", "solar", "ror"], str] | None,
        Field(
            description="For what depends on the weather: a generator of the network "
            "whose `p_max_pu` over time all new ones get. Without one, they are left "
            "out. get_data_recipe has those that fit"
        ),
    ] = None


class CostOptions(RecipeOptions):
    year: Annotated[CostYear, Field(description="Whose technology to take")] = 2030
    discount_rate: Annotated[float, Field(ge=0, le=1)] = 0.07
    technologies: Annotated[
        dict[str, Technology | None] | None,
        Field(
            description="What the carriers of generators and stores are in the cost "
            'data, such as {"gas": "CCGT", "wind": "onwind"}. Those with the same name '
            "need not be here. null leaves a carrier as it is"
        ),
    ] = None


class DataSource(TypedDict):
    dataset: str
    name: str
    version: str
    licence: str
    link: Annotated[str, Field(pattern="^https://")]


class Part(TypedDict):
    options: dict[str, Any]
    created: dict[ComponentType, list[str]]
    source: DataSource


TYPES: dict[PartName, type[RecipeOptions]] = {
    "demand": DemandOptions,
    "power_plants": PlantOptions,
    "costs": CostOptions,
}
CREATES: dict[PartName, set[ComponentType]] = {
    "demand": {"Load"},
    "power_plants": {"Generator", "Store", "Carrier"},
    "costs": set(),
}
"""Only these may be replaced, whatever a file says."""
PART = TypeAdapter(Part)
Recipe = dict[PartName, Part]


def read(n: pypsa.Network) -> Recipe:
    """A file can come from anywhere, so a part that makes no sense is left out."""
    found = n.meta.get(META)
    recipe: Recipe = {}
    for name in PARTS if isinstance(found, dict) else ():
        try:
            part = PART.validate_python((found or {}).get(name))
        except ValidationError:
            continue
        model = TYPES[name]
        # A later version may have more options.
        known = {k: v for k, v in part["options"].items() if k in model.model_fields}
        try:
            options = model.model_validate(known)
        except ValidationError:
            # What it has created is still needed, so that it is not added twice.
            options = model()
        part["options"] = options.model_dump(mode="json")
        part["created"] = {
            type_: names
            for type_, names in part["created"].items()
            if type_ in CREATES[name]
        }
        recipe[name] = part
    return recipe


def write(n: pypsa.Network, recipe: Recipe) -> None:
    # A new dict, because copies of a network may share the old one.
    meta = {k: v for k, v in n.meta.items() if k != META}
    n.meta = {**meta, META: recipe} if recipe else meta


def existing(n: pypsa.Network, part: Part) -> dict[ComponentType, list[str]]:
    """What a part has created and nobody has deleted."""
    found = {}
    for type_, names in part["created"].items():
        # A composite is only deleted as a whole.
        static = groups.outside_composites(grid.components(n, type_).static)
        known = set(static.index.get_level_values("name"))
        found[type_] = [name for name in names if name in known]
    return found


def forget(n: pypsa.Network, type_: ComponentType, names: list[str]) -> None:
    """Something new with the name of what is deleted is not the recipe's."""
    recipe, gone = read(n), set(names)
    is_changed = False
    for part in recipe.values():
        before = part["created"].get(type_, [])
        if not gone.isdisjoint(before):
            part["created"][type_] = [name for name in before if name not in gone]
            is_changed = True
    if is_changed:
        write(n, recipe)


def follow_renames(n: pypsa.Network, type_: ComponentType, new: dict[str, str]) -> None:
    """Keep the recipe of what is about to get another name."""
    recipe = read(n)
    if not recipe:
        return

    def rename(name: str) -> str:
        return new.get(name, name)

    for part in recipe.values():
        part["created"] = {
            t: [rename(x) if t == type_ else x for x in names]
            for t, names in part["created"].items()
        }
        options = part["options"]
        if type_ == "Bus" and options.get("shares"):
            options["shares"] = {rename(k): v for k, v in options["shares"].items()}
        if type_ == "Carrier" and "bus_carrier" in options:
            options["bus_carrier"] = rename(options["bus_carrier"])
        if type_ == "Generator" and options.get("profiles"):
            options["profiles"] = {k: rename(v) for k, v in options["profiles"].items()}
    costs = recipe.get("costs")
    if type_ == "Carrier" and costs is not None:
        # Under its new name, a carrier is no longer found by itself.
        known = costs["options"].get("technologies") or {}
        alike = {k: AUTOMATIC[k] for k in new if k in AUTOMATIC and k not in known}
        merged = {**alike, **known}
        costs["options"]["technologies"] = {
            rename(k): v for k, v in merged.items()
        } or None
    write(n, recipe)


AUTOMATIC: dict[str, Technology] = {
    "onwind": "onwind",
    "offwind": "offwind",
    "solar": "solar",
    "ror": "ror",
    "OCGT": "OCGT",
    "CCGT": "CCGT",
    "coal": "coal",
    "lignite": "lignite",
    "nuclear": "nuclear",
    "oil": "oil",
    "biomass": "biomass",
    "waste": "waste CHP",
    "PHS": "PHS",
    "battery": "battery",
}
"""The technology of the cost data for carriers that the power plants get."""


def in_words(name: PartName, options: dict[str, Any]) -> str:
    """Short, for the log and the proposal."""
    text = f"{NAMES[name]} of {options['year']}"
    if options.get("countries"):
        text += f" in {', '.join(options['countries'])}"
    return text


def changes(old: pypsa.Network, new: pypsa.Network) -> list[str]:
    """What differs in the recipe, in words."""
    before, after = read(old), read(new)
    found = [
        f"Published data: {in_words(name, part['options'])}, from "
        f"{part['source']['name']} {part['source']['version']}"
        for name, part in after.items()
        if name not in before or before[name] != part
    ]
    gone = [f"Without the recipe for {NAMES[x]}" for x in before if x not in after]
    return found + gone
