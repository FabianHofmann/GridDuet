"""Every function of the application. The GUI and the agent both call these."""

import os
from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Any, Literal

import pandas as pd
import pypsa
from pydantic import BaseModel, ConfigDict, Field

from pypsa_gui import grid
from pypsa_gui.example import build_example
from pypsa_gui.grid import ActionError, ComponentType, Json
from pypsa_gui.registry import action
from pypsa_gui.session import Session


class Ref(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: ComponentType
    name: str


class Component(Ref):
    values: Annotated[
        dict[str, Any],
        Field(
            description="Attribute values. A list with one value per snapshot sets a "
            "time series. Use 'inf' for no limit and null for not set."
        ),
    ] = {}


class Update(Component):
    new_name: str | None = None


Limit = Annotated[int, Field(ge=1)]


def label(items: list[Any]) -> str:
    names = ", ".join(f"{i.type} '{i.name}'" for i in items[:5])
    return names + (f" and {len(items) - 5} more" if len(items) > 5 else "")


@action()
def get_state(
    s: Session,
    log_entries: Annotated[int, Field(ge=0, description="How many recent ones")] = 20,
) -> Json:
    """Start here. Get an overview of the shared session.

    Returns the open network, component counts, the selection, the status of the
    optimization, requests that wait for confirmation, and the recent log.
    """
    return s.summary(log_entries)


@action()
def describe_type(s: Session, type: ComponentType) -> list[Json]:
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
    limit: Limit = 100,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> Json:
    """Get components and their input values, optionally by type and names.

    Attributes at their default value are left out; see describe_type.
    """
    types = [type] if type else list(grid.LIST_NAMES)
    found = [
        (t, name)
        for t in types
        for name in grid.components(s.network, t).static.index
        if names is None or name in names
    ]
    page = found[offset : offset + limit]
    items = [grid.read(s.network, t, name, include_series) for t, name in page]
    return {"total": len(found), "items": items}


@action(
    summary=lambda s, components: f"Create {label(components)}",
    edits_network=True,
)
def create_components(
    s: Session, components: Annotated[list[Component], Field(min_length=1)]
) -> Json:
    """Create components. All are created, or none if one is invalid.

    List buses before the components that use them. Buses use `x` for longitude and
    `y` for latitude.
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


@action(
    summary=lambda s, components: (
        f"Select {label(components)}" if components else "Clear the selection"
    )
)
def select(s: Session, components: list[Ref]) -> Json:
    """Set the shared selection, which the human sees in every view.

    An empty list clears it.
    """
    for c in components:
        grid.require(s.network, c.type, c.name)
    s.selection = [c.model_dump() for c in components]
    return {"selection": s.selection}


@action()
def list_files(s: Session) -> list[str]:
    """List the network files (.nc) in the workspace folder."""
    files = (p.relative_to(s.workspace) for p in s.workspace.rglob("*.nc"))
    return sorted(str(p) for p in files if not p.name.startswith("."))


def confirm_replace(s: Session, **_: Any) -> str | None:
    if not s.dirty:
        return None
    return "Replace the open network. Its unsaved changes will be lost."


@action(
    summary=lambda s, template, **_: f"New network ({template})",
    confirm=confirm_replace,
)
def new_network(
    s: Session,
    template: Literal["empty", "example"] = "empty",
    start: Annotated[
        datetime, Field(description="First snapshot of an empty network")
    ] = datetime(2030, 1, 1),
    hours: Annotated[int, Field(ge=1, le=8784, description="Hourly snapshots")] = 24,
) -> Json:
    """Open a new network: empty with hourly snapshots, or the example.

    Needs a confirmation if there are unsaved changes.
    """
    if template == "example":
        network = build_example()
    else:
        snapshots = pd.date_range(start.replace(tzinfo=None), periods=hours, freq="h")
        network = pypsa.Network(name="New network", snapshots=snapshots)
    s.replace_network(network, None)
    return s.summary(0)["network"]


@action(summary=lambda s, path: f"Load '{path}'", confirm=confirm_replace)
def load_network(s: Session, path: str) -> Json:
    """Open a network file from the workspace folder.

    Needs a confirmation if there are unsaved changes.
    """
    file = s.file(path)
    if not file.is_file():
        raise ActionError(f"The file '{path}' does not exist.")
    network = pypsa.Network(file)
    grid.is_supported(network)
    s.replace_network(network, str(file.relative_to(s.workspace)))
    return s.summary(0)["network"]


def save_path(s: Session, path: str | None) -> str:
    target = path or s.path
    if target is None:
        raise ActionError("Give a file name: this network has no file yet.")
    return target


def confirm_overwrite(s: Session, path: str | None) -> str | None:
    target = save_path(s, path)
    return f"Overwrite the file '{target}'." if s.file(target).exists() else None


@action(
    summary=lambda s, path: f"Save as '{save_path(s, path)}'",
    confirm=confirm_overwrite,
)
def save_network(s: Session, path: str | None = None) -> Json:
    """Save the network to a file in the workspace folder, by default to its own.

    Results are saved too if they are up to date. Overwriting a file needs a
    confirmation.
    """
    file = s.file(save_path(s, path))
    file.parent.mkdir(parents=True, exist_ok=True)
    current = s.results if not s.results_outdated and s.results else s.network
    partial = file.with_name(f".{file.stem}.partial.nc")
    try:
        current.export_to_netcdf(partial)
        os.replace(partial, file)
    finally:
        partial.unlink(missing_ok=True)
    s.path = str(file.relative_to(s.workspace))
    s.saved_state_id = s.state_id
    return {"path": s.path}


@action(summary=lambda s: "Start the optimization")
def optimize(s: Session) -> Json:
    """Start the cost optimization with HiGHS and return at once.

    Poll get_state until `optimization.status` is no longer 'running', then call
    get_results.
    """
    return asdict(s.start_run())


@action()
def get_results(
    s: Session,
    type: ComponentType | None = None,
    name: str | None = None,
    limit: Limit = 50,
) -> Json:
    """Get the results of the last optimization.

    Without arguments: objective and one table per component type, at most `limit`
    rows each. With `type` and `name`: the time series of that component.
    `outdated` is true if the network changed since.
    """
    if s.results is None:
        raise ActionError("There are no results. Call optimize first.")
    if (type is None) != (name is None):
        raise ActionError("Give both `type` and `name`, or neither.")
    head = {
        "outdated": s.results_outdated,
        "objective": grid.to_json(s.results.objective),
    }
    if type is not None and name is not None:
        return head | grid.result_series(s.results, type, name)
    return head | grid.result_tables(s.results, limit)


@action(
    summary=lambda s: (
        f"Undo: {s.undo_steps[-1].summary}" if s.undo_steps else "Undo nothing"
    )
)
def undo(s: Session) -> Json:
    """Take back the last change of the network, whoever made it."""
    if not s.undo_steps:
        raise ActionError("There is nothing to undo.")
    step = s.undo_steps.pop()
    s.network, s.state_id = step.network, step.state_id
    s.prune_selection()
    return {"undone": step.summary}
