"""Choose components by what they have in common, so that nobody has to list them."""

import re
from collections.abc import Sequence
from typing import Annotated, Any

import pandas as pd
import pypsa
from pydantic import BaseModel, ConfigDict, Field

from gridduet.core import grid, groups
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import ActionError
from gridduet.core.refs import Ref

NAME = "name"
SOURCE = "{bus}"
"""Stands for the name of the bus in what is repeated for each bus."""


class Range(BaseModel):
    """Numbers between two others, both included."""

    model_config = ConfigDict(extra="forbid")
    min: float | None = None
    max: float | None = None


One = str | float | bool | None
Wanted = One | Range | list[One]
Where = Annotated[
    dict[str, Wanted],
    Field(
        min_length=1,
        description="What all of them have in common, for example "
        '{"carrier": ["solar", "onwind"], "country": "DE"}. Each key is `name`, an '
        "attribute, a column, or a group such as `bus_carrier` or an added one, also "
        "one that only the buses have. A list means any of its values, `*` in a text "
        'stands for any characters, null for empty, and {"min": 1, "max": 5} for a '
        "range. A line or link has the `bus` and `bus_carrier` of each of its ends, "
        "but a country only if all ends are in it: for one end, use `bus0` or `bus1`. "
        "Results such as `p_nom_opt` are no keys",
    ),
]


class Many(BaseModel):
    """All components of a type that have something in common."""

    model_config = ConfigDict(extra="forbid")
    type: ComponentType
    where: Where


def find(
    n: pypsa.Network,
    type_: ComponentType,
    where: dict[str, Wanted],
    scenario: str | None = None,
) -> list[str]:
    """The names of all that fit, at least one.

    Without a scenario, they must be the same in all of them.
    """
    if scenario is None and n.has_scenarios:
        found: list[list[str]] = []
        problem = None
        for name in n.scenarios:
            try:
                found.append(find(n, type_, where, str(name)))
            except ActionError as error:
                problem = error
                found.append([])
        if any(names != found[0] for names in found):
            raise ActionError(
                f"Which {type_} has {words(where)} differs between the scenarios. "
                "Give a `scenario` if possible, or the names."
            )
        if problem is not None:
            raise problem
        return found[0]
    fits = pd.Series(True, index=grid.names(n, type_))
    for key, wanted in where.items():
        fits &= fitting(n, type_, key, wanted, scenario)
    if not fits.any():
        rest = f" with {words(where)}" if where else ""
        raise ActionError(f"There is no {type_}{rest}.")
    return [str(name) for name in fits.index[fits]]


def fitting(
    n: pypsa.Network,
    type_: ComponentType,
    key: str,
    wanted: Wanted,
    scenario: str | None,
) -> pd.Series:
    """Which components have a value. An unknown text is most likely a typo."""
    columns, is_any = values(n, type_, key, scenario)
    result = pd.Series(False, index=grid.names(n, type_))
    unconnected = pd.concat([column.map(is_open) for column in columns], axis=1)
    alone = unconnected.astype(bool).all(axis=1)
    for one in wanted if isinstance(wanted, list) else [wanted]:
        hits = [
            column.map(lambda cell, one=one: is_like(cell, one)) for column in columns
        ]
        table = pd.concat(hits, axis=1).astype("boolean")
        # Further buses of a link may be empty. They count only if that is wanted.
        fits = (table.any(axis=1) if is_any else table.all(axis=1)).astype(bool)
        # One without any bus has nothing that it could take from there.
        fits = fits.mask(alone, bool(is_like("", one)))
        if not fits.any() and isinstance(one, str):
            raise ActionError(f"There is no {type_} with {words({key: one})}.")
        result |= fits
    return result


def is_open(cell: Any) -> bool:
    return cell is ...


def is_like(cell: Any, wanted: One | Range) -> bool | None:
    if cell is ...:
        return None
    if isinstance(wanted, Range):
        if not isinstance(cell, int | float) or isinstance(cell, bool):
            return False
        above = wanted.min is None or cell >= wanted.min
        return above and (wanted.max is None or cell <= wanted.max)
    cell = grid.to_json(cell)
    if wanted is None or wanted == "":
        return cell is None or cell == ""
    if isinstance(wanted, str):
        if cell == "":
            return False
        pattern = ".*".join(map(re.escape, wanted.split("*")))
        return cell is not None and bool(re.fullmatch(pattern, str(cell), re.DOTALL))
    return isinstance(cell, bool) == isinstance(wanted, bool) and cell == wanted


def values(
    n: pypsa.Network, type_: ComponentType, key: str, scenario: str | None
) -> tuple[list[pd.Series], bool]:
    """What the components have for a key, and whether one of several is enough.

    A branch has a value for each of its buses. As in the groups, it belongs to the
    energy carrier of any of them, but to a country only if all are there.
    """
    c = grid.components(n, type_)
    index = grid.names(n, type_)

    def one(data: Any) -> Any:
        if not n.has_scenarios:
            return data
        if len(data) == 0:
            return data.droplevel("scenario")
        return data.xs(scenario or n.scenarios[0], level="scenario")

    if key == NAME:
        return [pd.Series(index, index=index, dtype=object)], False
    if key in groups.custom(n):
        try:
            return [one(groups.resolved(c, key)).astype(object)], False
        except ValueError as error:
            raise ActionError(str(error)) from error
    if key in c.defaults.index and c.defaults.status[key].startswith("Output"):
        raise ActionError(
            f"'{key}' is a result, and `where` reads the inputs. Find the components "
            "in the results and give their names."
        )
    static = one(c.static)
    if key in static:
        varying = c.dynamic.get(key)
        if varying is not None and not varying.columns.empty:
            raise ActionError(f"'{key}' of a {type_} can change over time.")
        return [static[key].astype(object)], False
    buses = one(grid.components(n, "Bus").static)
    ends = [static[column] for column in grid.bus_columns(c)]
    is_any = key in {"bus", "bus_carrier"}
    if type_ == "Bus" and is_any:
        source = buses.index.to_series() if key == "bus" else buses.carrier
        return [source.astype(object)], True
    source = None
    if key == "bus":
        source = buses.index.to_series()
    elif key == "bus_carrier":
        source = buses.carrier
    elif key in buses and key not in groups.TAGS and is_added(n, key):
        source = buses[key]
    if source is None or not ends:
        if key in groups.TAGS:
            return [pd.Series("", index=index, dtype=object)], False
        raise ActionError(
            f"A {type_} has no '{key}'. See describe_type, and get_groups for the "
            "groups."
        )
    # `...` marks an end that is not connected.
    known = source.astype(object).to_dict()
    found = [
        end.map(lambda bus: known.get(bus, "") if bus else ...).astype(object)
        for end in ends
    ]
    if is_any:
        return found, True

    def shared(cells: tuple[Any, ...]) -> Any:
        """What all ends have, or nothing, as in the groups."""
        given = {"" if pd.isna(cell) else cell for cell in cells if cell is not ...}
        return given.pop() if len(given) == 1 else ""

    labels = [shared(cells) for cells in zip(*found, strict=True)]
    return [pd.Series(labels, index=index, dtype=object)], False


def is_added(n: pypsa.Network, column: str) -> bool:
    """Not an attribute of the bus itself, such as its voltage."""
    return column not in grid.components(n, "Bus").defaults.index


def chosen(
    n: pypsa.Network, components: Sequence[Ref] | None, all_of: Sequence[Many] | None
) -> list[Ref]:
    """What is listed and what fits a description, each once."""
    if not components and not all_of:
        raise ActionError("Give `components` or `all_of`.")
    found = {(ref.type, ref.name): ref for ref in components or []}
    for many in all_of or []:
        for name in find(n, many.type, many.where):
            found.setdefault((many.type, name), Ref(type=many.type, name=name))
    return list(found.values())


def few(names: list[str]) -> list[str]:
    """Enough to see what an action did. All of thousands would only fill the memory
    of the agent."""
    if len(names) <= 100:
        return names
    return [*names[:20], f"… and {len(names) - 20} more"]


def named(
    n: pypsa.Network,
    type_: ComponentType,
    names: list[str] | None,
    where: dict[str, Wanted] | None,
    scenario: str | None = None,
) -> list[str] | None:
    """The names that an action is about, or None for all of the type."""
    if where is None:
        return names
    if names is not None:
        raise ActionError("Give either `names` or `where`.")
    return find(n, type_, where, scenario)


def words(where: dict[str, Wanted]) -> str:
    return " and ".join(f"{key} {word(wanted)}" for key, wanted in where.items())


def word(wanted: Wanted) -> str:
    if isinstance(wanted, list):
        more = f" or {len(wanted) - 5} more" if len(wanted) > 5 else ""
        return " or ".join(map(word, wanted[:5])) + more
    if isinstance(wanted, Range):
        low = "" if wanted.min is None else f"from {wanted.min:g}"
        high = "" if wanted.max is None else f"up to {wanted.max:g}"
        return " ".join(filter(None, (low, high))) or "with any number"
    if wanted is None or wanted == "":
        return "empty"
    return f"{wanted:g}" if isinstance(wanted, float) else f"'{wanted}'"


def plural(type_: ComponentType) -> str:
    return CATALOGUE[type_].plural.replace("_", " ")


def label(all_of: Sequence[Many]) -> str:
    return " and ".join(f"all {plural(x.type)} with {words(x.where)}" for x in all_of)


def each_bus(where: dict[str, Wanted]) -> str:
    return f"each bus with {words(where)}" if where else "each bus"


def repeat(value: Any, bus: str) -> Any:
    """Put the name of a bus into a text, or into all texts of a dict."""
    if isinstance(value, dict):
        return {key: repeat(each, bus) for key, each in value.items()}
    return value.replace(SOURCE, bus) if isinstance(value, str) else value


def buses_for(n: pypsa.Network, name: str, where: dict[str, Wanted]) -> list[str]:
    """The buses to repeat something for."""
    if SOURCE not in name:
        raise ActionError(f"With `for_each_bus`, the name needs {SOURCE} in it.")
    return find(n, "Bus", where)
