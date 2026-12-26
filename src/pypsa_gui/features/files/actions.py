"""Create, open and save networks."""

from datetime import datetime
from typing import Annotated, Literal

import pandas as pd
import pypsa
from pydantic import Field

from pypsa_gui.core import parts
from pypsa_gui.core.document import Document
from pypsa_gui.core.example import build_example
from pypsa_gui.core.grid import ActionError, Json
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import NetworkInfo, OpenNetwork, Session


@action()
def list_files(s: Session) -> list[str]:
    """List the network files (.nc) in the workspace folder."""
    files = (p.relative_to(s.workspace) for p in s.workspace.rglob("*.nc"))
    return sorted(str(p) for p in files if not p.name.startswith("."))


@action(
    summary=lambda s, template="empty", **_: f"New network ({template})",
    shows_network=True,
)
def new_network(
    s: Session,
    template: Literal["empty", "example"] = "empty",
    start: Annotated[
        datetime, Field(description="First snapshot of an empty network")
    ] = datetime(2030, 1, 1),
    hours: Annotated[int, Field(ge=1, le=8784, description="Hourly snapshots")] = 24,
) -> NetworkInfo:
    """Make a new network: empty with hourly snapshots, or the example.

    It is shown from then on, and the others stay open. show_cases goes back to them.
    """
    if template == "example":
        network = build_example()
    else:
        snapshots = pd.date_range(start.replace(tzinfo=None), periods=hours, freq="h")
        network = pypsa.Network(name="New network", snapshots=snapshots)
    s.add_network(network, None)
    return s.summary(0)["network"]


def opened(s: Session, path: str) -> Document | None:
    """The open network that has this file."""
    file = s.file(path)
    return next((d for d in s.documents if d.path and s.file(d.path) == file), None)


def losses(document: Document) -> str | None:
    """What is gone for good without this network."""
    lost = ["unsaved changes"] if document.dirty else []
    if document.solved is not None and document.run_key != document.saved_run:
        lost.append("results that are in no file")
    if document.proposal is not None:
        lost.append("the changes that the agent proposes")
    if document.is_running:
        lost.append("the running optimization")
    if not lost:
        return None
    return f"This loses {', '.join(lost[:-1]) + ' and ' * (len(lost) > 1) + lost[-1]}."


def confirm_load(s: Session, path: str) -> str | None:
    document = opened(s, path)
    if document is None:
        return None
    if lost := losses(document):
        return f"Open '{path}' again. {lost}"
    if s.actor == "agent" and s.preview:
        return f"Open '{path}' again. This also ends undo."
    return None


def opened_id(s: Session, path: str) -> int:
    return (opened(s, path) or s.document).id


@action(
    summary=lambda s, path: f"Load '{path}'",
    confirm=confirm_load,
    shows_network=True,
    about=opened_id,
)
def load_network(s: Session, path: str) -> NetworkInfo:
    """Open a network file from the workspace folder and show it.

    The other networks stay open, see show_cases. A file that is open already is read
    again, and the human may have to confirm that.
    """
    file = s.file(path)
    if not file.is_file():
        raise ActionError(f"The file '{path}' does not exist.")
    network = parts.load(file)
    document = opened(s, path)
    path = str(file.relative_to(s.workspace))
    if document is None:
        s.add_network(network, path)
    else:
        s.show_network(document)
        s.replace_network(network, path)
    return s.summary(0)["network"]


Name = Annotated[str, Field(min_length=1, max_length=100)]


def called(name: str | None) -> str:
    return f" as '{name}'" if name else ""


WAITS = (
    "Not while your changes wait for the human, because the copy would not have them. "
    "Discard them first and repeat them in the copy, or call propose_changes."
)


def run_time(s: Session) -> str:
    """When the results are from, in the time of this computer."""
    ended = s.run and s.run.finished
    if s.run is None or s.run.status != "solved" or not ended:
        return "before"
    return f"at {datetime.fromisoformat(ended).astimezone():%H:%M}"


def name_copy(s: Session, name: str | None = None, last_run: bool = False) -> str:
    what = "Keep the results" if last_run else "Duplicate the network"
    return f"{what}{called(name)}"


@action(summary=name_copy)
def duplicate_network(
    s: Session,
    name: Name | None = None,
    last_run: Annotated[
        bool,
        Field(
            description="Copy the inputs and results of the last run, to compare later "
            "ones with them. The shown network stays"
        ),
    ] = False,
) -> OpenNetwork:
    """Copy the shown network with its results and show the copy.

    Then change the copy and compare it with the one it is from, see show_cases. The
    undo steps, a proposal and a running optimization stay with that one.
    """
    own = s.names()[s.document.id]
    if last_run:
        if s.solved is None:
            raise ActionError("There are no results to keep. Call optimize first.")
        copy = s.copy_shown(name or f"{own}, run {run_time(s)}", as_solved=True)
    else:
        if s.actor == "agent" and s.proposal is not None:
            raise ActionError(WAITS)
        copy = s.copy_shown(name or f"Copy of {own}")
        s.show_network(copy)
    return next(each for each in s.summary(0)["networks"] if each["id"] == copy.id)


NetworkId = Annotated[int, Field(description="From `networks` in get_state")]


@action(
    summary=lambda s, network, name: (
        f"Rename '{s.names().get(network, network)}' to '{name}'"
    ),
    any_network=True,
)
def rename_network(s: Session, network: NetworkId, name: Name) -> OpenNetwork:
    """Give an open network another name. Its file gets it when it is saved."""
    document = s.require_network(network)
    if not name.strip():
        raise ActionError("A network needs a name.")
    document.name = name.strip()
    return next(d for d in s.summary(0)["networks"] if d["id"] == network)


def confirm_close(s: Session, network: int) -> str | None:
    document = s.require_network(network)
    name = s.names()[network]
    if lost := losses(document):
        return f"Close '{name}'. {lost}"
    if s.actor == "agent" and s.preview:
        return f"Close '{name}'. This also ends undo."
    return None


@action(
    summary=lambda s, network: f"Close '{s.names().get(network, network)}'",
    confirm=confirm_close,
    any_network=True,
    about=lambda s, network: network,
)
def close_network(s: Session, network: NetworkId) -> list[OpenNetwork]:
    """Close a network. Its file stays. The human may have to confirm it."""
    s.close_network(s.require_network(network))
    return s.summary(0)["networks"]


def save_path(s: Session, path: str | None) -> str:
    target = path or s.path
    if target is None:
        raise ActionError("Give a file name: this network has no file yet.")
    other = opened(s, target)
    if other is not None and other is not s.document:
        name = s.names()[other.id]
        raise ActionError(f"'{target}' is the file of '{name}', which is open.")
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

    Results are saved too if they are up to date, and so is the report. The human has to
    confirm that you overwrite a file.
    """
    file = s.file(save_path(s, path))
    file.parent.mkdir(parents=True, exist_ok=True)
    s.save(file)
    return {"path": s.path}
