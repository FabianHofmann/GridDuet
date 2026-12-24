"""Read, create, change and delete components."""

from typing import Annotated, Any, TypedDict

from pydantic import Field

from pypsa_gui.core import grid
from pypsa_gui.core.catalogue import CATALOGUE, ComponentType
from pypsa_gui.core.grid import Attribute, Item, Json
from pypsa_gui.core.refs import Ref, label
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session


class Component(Ref):
    values: Annotated[
        dict[str, Any],
        Field(
            default_factory=dict,
            description="Attribute values. A list with one value per snapshot sets a "
            "time series. Use 'inf' for no limit and null for not set.",
        ),
    ]


class Update(Component):
    new_name: str | None = None


class Items(TypedDict):
    total: int
    items: list[Item]


@action()
def describe_type(s: Session, type: ComponentType) -> list[Attribute]:
    """List the input attributes of a component type: unit, default and meaning."""
    return grid.describe(s.network, type)


@action()
def get_components(
    s: Session,
    type: ComponentType | None = None,
    names: list[str] | None = None,
    include_series: Annotated[
        bool, Field(description="Return the values of time series as well")
    ] = False,
    limit: Annotated[int, Field(ge=1)] = 100,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> Items:
    """Get components and their input values, optionally by type and names.

    Attributes at their default value are left out; see describe_type.
    """
    wanted = None if names is None else set(names)
    total = 0
    items: list[Item] = []
    for t in [type] if type else CATALOGUE:
        found = [
            name
            for name in grid.components(s.network, t).static.index
            if wanted is None or name in wanted
        ]
        start = max(0, offset - total)
        page = found[start : start + limit - len(items)]
        items += grid.read(s.network, t, page, include_series)
        total += len(found)
    return {"total": total, "items": items}


@action(
    summary=lambda s, components: f"Create {label(components)}",
    edits_network=True,
)
def create_components(
    s: Session, components: Annotated[list[Component], Field(min_length=1)]
) -> Json:
    """Create components. All are created, or none if one is invalid.

    List buses before the components that use them. Buses use `x` for longitude and
    `y` for latitude. A link or process can connect more buses with `bus2`, `bus3` and
    so on, each with its own `efficiency2` or `rate2`. Prefer a Store with `max_hours`
    to a StorageUnit, which PyPSA is going to remove.
    """
    for c in components:
        grid.create(s.network, c.type, c.name, c.values)
    return {"created": [c.name for c in components]}


@action(
    summary=lambda s, components: f"Edit {label(components)}",
    edits_network=True,
)
def update_components(
    s: Session, components: Annotated[list[Update], Field(min_length=1)]
) -> Json:
    """Change values of components, or rename them. All change, or none."""
    for c in components:
        grid.require(s.network, c.type, c.name)
        grid.set_values(s.network, c.type, c.name, c.values)
        if c.new_name is not None and c.new_name != c.name:
            grid.rename(s.network, c.type, c.name, c.new_name)
            for ref in s.selection:
                if (ref["type"], ref["name"]) == (c.type, c.name):
                    ref["name"] = c.new_name
    return {"updated": [c.new_name or c.name for c in components]}


def deletions(s: Session, components: list[Ref]) -> list[tuple[str, str]]:
    for c in components:
        grid.require(s.network, c.type, c.name)
    direct = [(c.type, c.name) for c in components]
    buses = [c.name for c in components if c.type == "Bus"]
    return list(dict.fromkeys([*direct, *grid.attached(s.network, buses)]))


def confirm_delete(s: Session, components: list[Ref]) -> str:
    extra = deletions(s, components)[len({(c.type, c.name) for c in components}) :]
    names = ", ".join(f"{c.type} '{c.name}'" for c in components)
    text = f"Delete {names}."
    if extra:
        attached = ", ".join(f"{t} '{name}'" for t, name in extra)
        text += f" This also deletes what is attached: {attached}."
    carriers = [c.name for c in components if c.type == "Carrier"]
    users = grid.count_users(s.network, carriers) if carriers else 0
    if users:
        text += f" {users} components still use it, and would lose its emissions."
    return text


@action(
    summary=lambda s, components: f"Delete {label(components)}",
    edits_network=True,
    confirm=confirm_delete,
)
def delete_components(
    s: Session, components: Annotated[list[Ref], Field(min_length=1)]
) -> Json:
    """Delete components. Deleting a bus also deletes what is attached to it.

    The human must confirm this in the GUI.
    """
    found = deletions(s, components)
    for type_, name in found:
        s.network.remove(type_, name)
    return {"deleted": [name for _, name in found]}
