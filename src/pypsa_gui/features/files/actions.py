"""Create, open and save networks."""

import os
from datetime import datetime
from typing import Annotated, Any, Literal

import pandas as pd
import pypsa
from pydantic import Field

from pypsa_gui.core import parts
from pypsa_gui.core.example import build_example
from pypsa_gui.core.grid import ActionError, Json
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import NetworkInfo, Session


@action()
def list_files(s: Session) -> list[str]:
    """List the network files (.nc) in the workspace folder."""
    files = (p.relative_to(s.workspace) for p in s.workspace.rglob("*.nc"))
    return sorted(str(p) for p in files if not p.name.startswith("."))


def confirm_replace(s: Session, **_: Any) -> str | None:
    if s.dirty:
        return "Replace the open network. Its unsaved changes will be lost."
    if s.actor == "agent" and s.preview:
        return "Replace the open network. This also ends undo."
    return None


@action(
    summary=lambda s, template, **_: f"New network ({template})",
    confirm=confirm_replace,
    works_on_draft=False,
)
def new_network(
    s: Session,
    template: Literal["empty", "example"] = "empty",
    start: Annotated[
        datetime, Field(description="First snapshot of an empty network")
    ] = datetime(2030, 1, 1),
    hours: Annotated[int, Field(ge=1, le=8784, description="Hourly snapshots")] = 24,
) -> NetworkInfo:
    """Open a new network: empty with hourly snapshots, or the example.

    The human may have to confirm it.
    """
    if template == "example":
        network = build_example()
    else:
        snapshots = pd.date_range(start.replace(tzinfo=None), periods=hours, freq="h")
        network = pypsa.Network(name="New network", snapshots=snapshots)
    s.replace_network(network, None)
    return s.summary(0)["network"]


@action(
    summary=lambda s, path: f"Load '{path}'",
    confirm=confirm_replace,
    works_on_draft=False,
)
def load_network(s: Session, path: str) -> NetworkInfo:
    """Open a network file from the workspace folder.

    The human may have to confirm it.
    """
    file = s.file(path)
    if not file.is_file():
        raise ActionError(f"The file '{path}' does not exist.")
    network = parts.load(file)
    s.replace_network(network, str(file.relative_to(s.workspace)))
    return s.summary(0)["network"]


def save_path(s: Session, path: str | None) -> str:
    target = path or s.path
    if target is None:
        raise ActionError("Give a file name: this network has no file yet.")
    return target


def confirm_overwrite(s: Session, path: str | None) -> str | None:
    target = save_path(s, path)
    is_own = s.path is not None and s.file(target) == s.file(s.path)
    if is_own and s.actor == "human":
        return None
    return f"Overwrite the file '{target}'." if s.file(target).exists() else None


@action(
    summary=lambda s, path: f"Save as '{save_path(s, path)}'",
    confirm=confirm_overwrite,
    works_on_draft=False,
)
def save_network(s: Session, path: str | None = None) -> Json:
    """Save the network to a file in the workspace folder, by default to its own.

    Results are saved too if they are up to date. The human has to confirm that you
    overwrite a file.
    """
    file = s.file(save_path(s, path))
    file.parent.mkdir(parents=True, exist_ok=True)
    current = s.solved if not s.results_outdated and s.solved else s.network
    partial = file.with_name(f".{file.stem}.partial.nc")
    try:
        current.export_to_netcdf(partial)
        os.replace(partial, file)
    finally:
        partial.unlink(missing_ok=True)
    s.path = str(file.relative_to(s.workspace))
    s.saved_state_id = s.state_id
    return {"path": s.path}
