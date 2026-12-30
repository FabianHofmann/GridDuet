"""Create, open and save networks."""

from datetime import datetime
from typing import Annotated, Literal, TypedDict

import pandas as pd
import pypsa
from pydantic import Field

from gridduet.core import kept, parts
from gridduet.core.document import Document
from gridduet.core.example import build_example
from gridduet.core.grid import ActionError, Json
from gridduet.core.parts import Cases
from gridduet.core.registry import action, later
from gridduet.core.session import (
    Download,
    NetworkInfo,
    OpenNetwork,
    Session,
    require_runs,
)
from gridduet.features.files.downloads import discard, file_of, start
from gridduet.features.files.presets import PRESETS, Kind, Preset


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

    list_presets has published ones, such as those of PyPSA-Eur.

    It is shown from then on, and the others stay open. show_cases goes back to them.
    """
    if template == "example":
        network = build_example()
    else:
        snapshots = pd.date_range(start.replace(tzinfo=None), periods=hours, freq="h")
        network = pypsa.Network(name="New network", snapshots=snapshots)
    s.add_network(network, None)
    return s.summary(0)["network"]


class PresetInfo(TypedDict):
    id: str
    name: str
    kind: Kind
    description: str
    megabytes: float
    """To download."""
    source: str
    has_results: bool
    """Whether it comes with the results of an optimization."""
    is_downloaded: bool


PresetId = Annotated[str, Field(description="From list_presets")]


def require_preset(preset: str) -> Preset:
    if preset not in PRESETS:
        known = ", ".join(PRESETS)
        raise ActionError(f"There is no preset '{preset}'. Choose from {known}.")
    return PRESETS[preset]


@action()
def list_presets(s: Session) -> list[PresetInfo]:
    """List published networks to start with, for example from PyPSA-Eur or PyPSA-DE.

    Those of several hundred MB cover a full year with all sectors. They need about
    2.5 GB of memory each, and are too large to optimize on most computers.
    """
    return [
        {
            "id": each.id,
            "name": each.name,
            "kind": each.kind,
            "description": each.description,
            "megabytes": round(each.size / 1e6, 1),
            "source": each.source,
            "has_results": each.has_results,
            "is_downloaded": file_of(each).is_file(),
        }
        for each in PRESETS.values()
    ]


def name_open(s: Session, preset: str) -> str:
    found = require_preset(preset)
    return f"{'Open' if file_of(found).is_file() else 'Download'} '{found.name}'"


@action(summary=name_open, any_network=True, uses_web=True)
def open_preset(s: Session, preset: PresetId) -> Download:
    """Open a published network. The first time, this downloads it.

    It returns at once. Call get_state with `wait` until `downloads` there does not have
    the preset any more, or says that it failed. A large one takes minutes. It is then
    shown, or only one of `networks` if the shown one was changed meanwhile. If it is in
    neither, the human has cancelled it. save_network needs a file name for it.
    """
    return start(s, require_preset(preset))


def name_discard(s: Session, preset: str) -> str:
    known = s.downloads.get(preset)
    what = "Delete"
    if known is not None:
        what = "Forget" if known["status"] == "failed" else "Cancel"
    return f"{what} the download of '{require_preset(preset).name}'"


@action(summary=name_discard, any_network=True)
def discard_download(s: Session, preset: PresetId) -> list[PresetInfo]:
    """Cancel the download of a preset, or free the space that it needs on the disk.

    After a failure, the first call only forgets that, and another one deletes the file.
    A network that was opened from it stays open.
    """
    discard(s, require_preset(preset))
    return list_presets(s)


def opened(s: Session, path: str) -> Document | None:
    """The open network that has this file, or can still get it.

    That is one that is being saved there, or gets it back if its new file fails.
    """
    file = s.file(path)
    saving = s.writing.get(file)
    return next(
        (
            d
            for d in s.documents
            if (saving is not None and saving.network == d.id)
            or any(p and s.file(p) == file for p in (d.path, d.written_path))
        ),
        None,
    )


def losses(document: Document) -> str | None:
    """What is gone for good without this network."""
    lost = ["unsaved changes"] if document.dirty else []
    if document.saving is not None and document.saving.version == document.version:
        lost = ["what is still being saved, if that fails"]
    if document.solved is not None and document.run_key != document.saved_run:
        lost.append("results that are in no file")
    if document.runs and document.batch_version != document.saved_batch:
        is_flow = document.workflow_info() is not None
        lost.append(f"the runs of the {'workflow' if is_flow else 'sensitivity'}")
    if document.proposal is not None:
        lost.append("the changes that the agent proposes")
    if document.is_running:
        lost.append("the running optimization")
    if document.is_queued:
        lost.append("the optimization that waits")
    if not lost:
        return None
    return f"This loses {', '.join(lost[:-1]) + ' and ' * (len(lost) > 1) + lost[-1]}."


def wait_for_files(s: Session, **_: object) -> None:
    """Until all files are complete, so that others can use the session meanwhile."""
    while saving := next(iter(list(s.writing.values())), None):
        saving.done.wait()
    # A run writes files, too.
    with parts.FILES:
        pass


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
    wait=wait_for_files,
)
def load_network(s: Session, path: str) -> NetworkInfo:
    """Open a network file from the workspace folder and show it.

    The other networks stay open, see show_cases. A file that is open already is read
    again, and the human may have to confirm that. If it has the runs of a sensitivity
    or a workflow, `sensitivity` or `workflow` in get_state has them.
    """
    file = s.file(path)
    if file in s.writing:
        raise ActionError(f"'{path}' is being saved again. Try it when that is done.")
    if not file.is_file():
        raise ActionError(f"The file '{path}' does not exist.")
    network = parts.load(file)
    problem = None
    try:
        runs = kept.read(file)
    except OSError as error:
        # The network counts more than its runs.
        runs, problem = None, str(error)
    document = opened(s, path)
    path = str(file.relative_to(s.workspace))
    if document is None:
        s.add_network(network, path, runs)
    else:
        s.show_network(document)
        s.replace_network(network, path, runs)
    if problem is not None:
        s.document.unread_runs = problem
        s.record("load_network", "failed", f"Read the runs in '{path}': {problem}")
    return s.summary(0)["network"]


Name = Annotated[str, Field(min_length=1, max_length=100)]


def called(name: str | None) -> str:
    return f" as '{name}'" if name else ""


WAITS = (
    "Not while your changes wait for the human, because the copy would not have them. "
    "Discard them first and repeat them in the copy, or call propose_changes."
)


def run_time(solved_at: str | None) -> str:
    """When results are from, in the time of this computer."""
    if solved_at is None:
        return "before"
    return f"at {datetime.fromisoformat(solved_at).astimezone():%H:%M}"


def name_copy(
    s: Session,
    name: str | None = None,
    last_run: bool = False,
    previous_run: bool = False,
    run: str | None = None,
) -> str:
    what = "Duplicate the network"
    if run is not None:
        return f"Open the run {run} as a network{called(name)}"
    if last_run or previous_run:
        what = f"Keep the {'previous results' if previous_run else 'results'}"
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
    previous_run: Annotated[
        bool,
        Field(
            description="Like `last_run`, but of the run before that one, to compare "
            "the last one with it"
        ),
    ] = False,
    run: Annotated[
        str | None,
        Field(
            description="Name of a solved run of the sensitivity or workflow: copy its "
            "inputs, "
            "with the changed value, and its results, to edit or save them"
        ),
    ] = None,
) -> OpenNetwork:
    """Copy the shown network with its results and show the copy.

    Then change the copy and compare it with the one it is from, see show_cases. The
    undo steps, a proposal and a running optimization stay with that one.
    """
    own = s.names()[s.document.id]
    if run is not None:
        if last_run or previous_run:
            raise ActionError("Give only one of `run`, `last_run` and `previous_run`.")
        require_runs([s.document], Cases(runs=[run]))
        info = s.document.sweep_info()
        title = f"{info['title']} " if info else ""
        copy = s.copy_shown(name or f"{own}, {title}{run}", of_run=run)
        s.show_network(copy)
    elif previous_run:
        if last_run:
            raise ActionError("Keep either the last run or the one before it.")
        before = s.document.previous
        if before is None:
            raise ActionError("There was no run with other results before this one.")
        known = s.with_run(before.run_key)
        if known is not None:
            raise ActionError(f"'{s.names()[known]}' has these results already.")
        copy = s.copy_shown(
            name or f"{own}, run {run_time(before.solved_at)}", as_previous=True
        )
    elif last_run:
        if s.solved is None:
            raise ActionError("There are no results to keep. Call optimize first.")
        copy = s.copy_shown(
            name or f"{own}, run {run_time(s.document.solved_at)}", as_solved=True
        )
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


def without_runs(s: Session, runs: bool | None) -> str:
    leaves_out = runs is False or (runs is None and not s.document.saves_runs)
    return ", without the runs" if leaves_out and s.document.batch_to_save else ""


def confirm_overwrite(
    s: Session, path: str | None, runs: bool | None = None, **_: object
) -> str | None:
    target = save_path(s, path)
    is_own = s.path is not None and s.file(target) == s.file(s.path)
    if is_own and s.document.unread_runs is not None:
        why = s.document.unread_runs
        return f"Overwrite '{target}'. This loses its runs, which cannot be read: {why}"
    if is_own and s.actor == "human":
        return None
    is_there = s.file(target) in s.writing or s.file(target).exists()
    return (
        f"Overwrite the file '{target}'{without_runs(s, runs)}." if is_there else None
    )


@action(
    summary=lambda s, path, runs=None, **_: (
        f"Save as '{save_path(s, path)}'{without_runs(s, runs)}"
    ),
    confirm=confirm_overwrite,
    works_on_draft=False,
)
def save_network(
    s: Session,
    path: str | None = None,
    wait: Annotated[
        bool,
        Field(
            description="Until the file is written, which takes up to a minute for a "
            "large network. Otherwise `network.saving` in get_state says when it is, "
            "and `save_problem` why it failed"
        ),
    ] = True,
    runs: Annotated[
        bool | None,
        Field(
            description="Whether the file gets the runs of the last sensitivity or "
            "workflow. Each adds its results, which are large in a large network. By "
            "default as before, see `network.saves_runs`, and at first yes"
        ),
    ] = None,
) -> Json:
    """Save the network to a file in the workspace folder, by default to its own.

    Results are saved too if they are up to date, and so are the report and the runs of
    the last sensitivity or workflow. The human has to confirm that you overwrite a
    file.
    """
    file = s.file(save_path(s, path))
    if runs is not None:
        s.document.saves_runs = runs
    file.parent.mkdir(parents=True, exist_ok=True)
    saving = s.save(file)
    answer: Json = {"path": s.path}

    def written() -> Json:
        saving.done.wait()
        if saving.problem is not None:
            raise ActionError(f"The file was not saved: {saving.problem}")
        return answer

    return later(written, now=answer, waits=wait)
