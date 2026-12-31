"""Custom constraints, and other changes to what PyPSA optimizes."""

import math
from typing import Annotated, Any, Literal, TypedDict

import numpy as np
import pandas as pd
import yaml
from pydantic import Field
from pypsa import composites
from pypsa.optimization.spec import spec as standard
from pypsa.optimization.spec.layers import flatten_patch

from gridduet.core import checks, grid, overrides
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.grid import ActionError, Json, Kind, Value
from gridduet.core.registry import action
from gridduet.core.session import Session, ViewRequest
from gridduet.features.constraints.examples import Example, examples

KINDS: dict[str, Kind] = {"float": "number", "int": "integer", "bool": "boolean"}

EntryKind = Literal[
    "constraints",
    "objective",
    "variables",
    "expressions",
    "parameters",
    "conditions",
    "mappings",
    "dimensions",
    "piecewise",
    "assumptions",
    "macros",
]


class Effect(TypedDict):
    """What an override does to one entry of the formulation."""

    kind: EntryKind
    key: str
    effect: Literal["adds", "changes", "removes"]


class OwnParameter(TypedDict):
    """Numbers that an override reads from the components, one for each."""

    name: str
    type: ComponentType
    description: str
    kind: Kind
    needs_all: bool
    """Without `missing` in its definition, each component needs a value."""
    values: dict[str, Value]
    """Only of the components that have one."""


class OverrideInfo(TypedDict):
    name: str
    definition: str
    """As YAML."""
    effects: list[Effect]
    parameters: list[OwnParameter]
    findings: list[str]
    """Why it may have no effect, such as a carrier that no component has."""


class Overrides(TypedDict):
    overrides: list[OverrideInfo]
    """In the order in which they apply. A later one wins."""
    problem: str | None
    """Why PyPSA cannot build the optimization with them."""
    examples: list[Example]


class FormulationEntry(TypedDict):
    kind: EntryKind
    key: str
    description: str
    definition: str
    """As YAML, with its `dims`, and its `where` and `expression` if it has some."""
    origin: Literal["pypsa", "composite", "override"]
    source: str | None
    """The composite type or the override that added it or changed it last."""


class Formulation(TypedDict):
    total: int
    entries: list[FormulationEntry]


OverrideName = Annotated[
    str, Field(description="Letters, digits and `_`, for example `gas_limit`")
]


@action()
def get_overrides(s: Session) -> Overrides:
    """Get the custom constraints of the network, and examples to start from.

    They are overrides of PyPSA: patches in YAML for the formulation of the
    optimization. They can add constraints, and change or remove those of PyPSA.
    """
    n = s.network
    problem = None
    try:
        if len(n.optimize.overrides):
            n.optimize.spec()
    except Exception as error:
        problem = overrides.readable(error)
    return {
        "overrides": [info(n, name) for name in n.optimize.overrides],
        "problem": problem,
        "examples": examples(n),
    }


def info(n: Any, name: str) -> OverrideInfo:
    patch = n.optimize.overrides[name]
    own = overrides.columns(n)
    return {
        "name": name,
        "definition": overrides.to_yaml(patch),
        "effects": effects(n, name),
        "parameters": [
            parameter(n, key, entry, *own[key])
            for key, entry in (patch.get("parameters") or {}).items()
            if key in own and type_of(own[key][0]) and is_static(entry)
        ],
        "findings": [
            found["text"]
            for found in checks.check_constraints(n)
            if found["name"] == name
        ],
    }


def effects(n: Any, name: str) -> list[Effect]:
    # PyPSA has noted which entries existed when the override was stored.
    entry = n.optimize.overrides._stored()[name]
    added = set(entry.get("creates", []))
    result: list[Effect] = []
    for path, content in flatten_patch(entry["patch"]).items():
        kind, _, key = path.partition(".")
        effect: Any = (
            "removes" if content is None else "adds" if path in added else "changes"
        )
        result.append({"kind": kind, "key": key, "effect": effect})  # type: ignore[typeddict-item]
    return result


def type_of(plural: str) -> ComponentType | None:
    return next((t for t, known in CATALOGUE.items() if known.plural == plural), None)


def is_static(entry: Json) -> bool:
    """One value for each component. A time series has no column of its own."""
    return len(set(entry.get("dims", [])) - {"scenario"}) == 1


def parameter(n: Any, name: str, entry: Json, plural: str, column: str) -> OwnParameter:
    type_ = type_of(plural)
    assert type_ is not None
    table = n.c[plural].static
    if n.has_scenarios:
        table = table.xs(n.scenarios[0], level="scenario")
    given = table[column] if column in table else pd.Series(dtype=object)
    kind = KINDS.get(entry.get("dtype", "float"), "text")
    values = {str(k): as_kind(grid.to_json(v), kind) for k, v in given.items()}
    return {
        "name": name,
        "type": type_,
        "description": str(entry.get("description", "")),
        "kind": kind,
        "needs_all": "missing" not in entry,
        "values": {k: v for k, v in values.items() if v is not None and v != ""},
    }


def as_kind(value: Value, kind: Kind) -> Value:
    """Files keep yes and no, and whole numbers, as numbers if there are gaps."""
    if isinstance(value, float) and kind == "boolean":
        return bool(value)
    if isinstance(value, float) and kind == "integer" and value.is_integer():
        return int(value)
    return value


def read(definition: str) -> Json:
    # PyPSA would also take the path of a file, which could be outside the workspace.
    try:
        content = yaml.safe_load(definition)
    except yaml.YAMLError as error:
        raise ActionError(f"This is no valid YAML: {error}") from error
    if not isinstance(content, dict) or not content:
        raise ActionError("The definition needs a section, such as `constraints`.")
    for section, entries in content.items():
        if not isinstance(entries, dict) or not entries:
            raise ActionError(f"The section `{section}` needs at least one entry.")
    return content


def label_set(
    s: Session,
    name: str,
    definition: str | None = None,
    values: dict[str, dict[str, Value]] | None = None,
    **_: Any,
) -> str:
    if definition is None:
        return f"Set {', '.join(values or {})} of the custom constraint '{name}'"
    is_known = name in s.network.optimize.overrides
    return f"{'Change' if is_known else 'Add'} the custom constraint '{name}'"


@action(summary=label_set, edits_network=True)
def set_override(
    s: Session,
    name: OverrideName,
    definition: Annotated[
        str | None,
        Field(
            description="YAML with sections such as `constraints`, `parameters`, "
            "`variables`, `expressions` and `objective`. Each has entries by their "
            "key. A new key needs all fields, for a constraint `description`, `dims`, "
            "`expression` and optionally `where`. A known key replaces only the "
            "fields it gives, and `null` removes the entry. Leave it out to change "
            "only `values`"
        ),
    ] = None,
    values: Annotated[
        dict[str, dict[str, Value]] | None,
        Field(
            description="Numbers of the components for its own parameters, such as "
            '{"generators_energy_budget": {"Munich gas": 500}}. Null takes one away, '
            "and the others stay"
        ),
    ] = None,
    replace: Annotated[
        bool, Field(description="Needed to change a definition that exists")
    ] = False,
) -> OverrideInfo:
    """Add a custom constraint to the optimization, or change what PyPSA optimizes.

    Look at the examples of get_overrides first, and find the names of variables and
    parameters with get_formulation. PyPSA checks the names and dimensions at once.
    The network keeps it, and each optimization applies it. If get_overrides has a
    `problem` because PyPSA has changed, check all of them. Then set one again with
    `replace`, which accepts the others as they are, too.

    To give each component a number of its own, declare a parameter such as
    `generators_energy_budget` with `missing: absent`, and set its `values`.
    """
    n: Any = s.network
    if definition is None:
        require(s, name)
        if not values:
            raise ActionError("Give a definition or values.")
    else:
        content = read(definition)
        if name in n.optimize.overrides and not replace:
            raise ActionError(f"There is a custom constraint '{name}' already.")
        try:
            store(n, name, content, replace)
        except Exception as error:
            raise ActionError(overrides.readable(error)) from error
    for parameter, given in (values or {}).items():
        set_column(n, info(n, name), parameter, given)
    return info(n, name)


def store(n: Any, name: str, content: Json, replace: bool) -> None:
    stored = n.optimize.overrides
    if replace and name in stored:
        try:
            n.optimize.spec()
        except Exception:
            # After an update of PyPSA, several may not fit any more. It refuses to
            # store one while another is outdated, so store all of them again.
            patches = overrides.patches(n) | {name: content}
            stored.clear()
            for key, patch in patches.items():
                stored.register(patch, name=key)
            return
    stored.register(content, name=name, overwrite=replace)


def set_column(
    n: Any, override: OverrideInfo, parameter: str, values: dict[str, Value]
) -> None:
    """Write what a parameter reads from the components, in all scenarios."""
    known = {p["name"]: p for p in override["parameters"]}
    if parameter not in known:
        raise ActionError(
            f"'{override['name']}' has no parameter '{parameter}' with a value for "
            f"each component. It has {list(known)}."
        )
    type_, kind = known[parameter]["type"], known[parameter]["kind"]
    plural, column = overrides.columns(n)[parameter]
    empty: Any = "" if kind == "text" else np.nan
    table = n.c[plural].static
    old = table[column] if column in table else pd.Series(empty, index=table.index)
    # Only objects can hold a gap beside yes and no.
    new = old.astype(float if kind in {"number", "integer"} else object)
    names = new.index.get_level_values("name")
    for name, value in values.items():
        grid.require(n, type_, name)
        given = empty if value is None else grid.coerce(name, kind, value)
        if value is not None and isinstance(given, float) and not math.isfinite(given):
            raise ActionError(f"'{name}' needs a finite number.")
        new[names == name] = given
    table[column] = new


def require(s: Session, name: str) -> None:
    if name not in s.network.optimize.overrides:
        raise ActionError(f"There is no custom constraint '{name}'.")


@action(
    summary=lambda s, name: f"Remove the custom constraint '{name}'",
    edits_network=True,
)
def remove_override(s: Session, name: OverrideName) -> Json:
    """Remove a custom constraint, or go back to what PyPSA does by itself."""
    require(s, name)
    try:
        s.network.optimize.overrides.unregister(name)
    except ValueError as error:
        raise ActionError(overrides.readable(error)) from error
    return {"removed": name}


@action()
def get_formulation(
    s: Session,
    search: Annotated[
        str, Field(description="Words in the name or the description")
    ] = "",
    kind: Annotated[EntryKind | None, Field(description="By default all")] = None,
    limit: Annotated[int, Field(ge=1)] = 20,
) -> Formulation:
    """Search what the optimization consists of, to use or change it in an override.

    That is the formulation of PyPSA with the custom constraints and the math of the
    composites. For example, `generators_p` is the variable with the power.
    """
    n = s.network
    sources: dict[str, tuple[str, str]] = {}
    try:
        content = n.optimize.spec().to_dict()
    except Exception:
        # Names are needed most to repair a constraint, so show those of PyPSA.
        content = standard().to_dict()
    else:
        for name, patch in composites.patches(n).items():
            sources |= {path: ("composite", name) for path in flatten_patch(patch)}
        for name, patch in overrides.patches(n).items():
            sources |= {path: ("override", name) for path in flatten_patch(patch)}
    words = search.lower().split()
    found: list[tuple[int, FormulationEntry]] = []
    for path, entry in flatten_patch(content).items():
        section, _, key = path.partition(".")
        if section not in SECTIONS or kind not in {None, section}:
            continue
        fields = dict(entry) if isinstance(entry, dict) else {"value": entry}
        description = str(fields.pop("description", ""))
        name = (key or section).lower()
        if not all(word in name or word in description.lower() for word in words):
            continue
        origin, source = sources.get(path, ("pypsa", None))
        # An exact name first, then names, then descriptions.
        rank = 0 if words == [name] else 1 if all(w in name for w in words) else 2
        found.append(
            (
                rank,
                {
                    "kind": section,  # type: ignore[typeddict-item]
                    "key": key or section,
                    "description": description,
                    "definition": overrides.to_yaml(fields),
                    "origin": origin,  # type: ignore[typeddict-item]
                    "source": source,
                },
            )
        )
    found.sort(key=lambda pair: (pair[0], SECTIONS.index(pair[1]["kind"])))
    return {"total": len(found), "entries": [entry for _, entry in found[:limit]]}


SECTIONS: tuple[str, ...] = EntryKind.__args__  # type: ignore[attr-defined]


@action(
    summary=lambda s, part=None, override=None, search="", kind="constraints", **_: (
        f"Show the custom constraint '{override}'"
        if override
        else "Show the formulation of the optimization"
        if part == "formulation" or (part is None and (search or kind != "constraints"))
        else "Show the sensitivity"
        if part == "sensitivity"
        else "Show the workflow"
        if part == "workflow"
        else "Show the optimization settings"
    )
)
def show_optimization(
    s: Session,
    part: Annotated[
        Literal["settings", "sensitivity", "workflow", "formulation"] | None,
        Field(
            description="The settings with the solver, the runs of run_sensitivity, "
            "the stages of set_workflow, or all that PyPSA optimizes. By default the "
            "settings, unless `override`, "
            "`search` or another `kind` is set"
        ),
    ] = None,
    override: Annotated[
        str | None, Field(description="Name of a custom constraint")
    ] = None,
    search: Annotated[str, Field(description="In the formulation")] = "",
    kind: Annotated[
        EntryKind | None, Field(description="In the formulation. Null shows everything")
    ] = "constraints",
) -> ViewRequest:
    """Show the optimization settings, the sensitivity, the workflow, a custom
    constraint or the formulation."""
    if override is not None:
        draft = s.proposal.network if s.proposal else None
        if draft is None or override not in draft.optimize.overrides:
            require(s, override)
    if override is not None:
        part = None
    elif part is None:
        part = "formulation" if search or kind != "constraints" else "settings"
    return s.show(
        "show_optimization", part=part, override=override, search=search, kind=kind
    )
