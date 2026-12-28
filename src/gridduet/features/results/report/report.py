"""A report about the network: blocks of text, numbers, charts and explanations.

Blocks keep what to show and not the numbers, so that they always have those of the last
run. Only what is written as text can be left behind, and says so. So does a comparison
with another network, which is not in the file: it keeps what it said when it was made.
"""

import re
from typing import Annotated, Any, Literal, TypedDict, cast
from uuid import uuid4

import numpy as np
import pypsa
from pydantic import BaseModel, ConfigDict, Field

from gridduet.core.document import Document
from gridduet.core.grid import ActionError
from gridduet.core.parts import Cases, ShownCases
from gridduet.core.refs import Shown
from gridduet.core.session import Session
from gridduet.features.results.changes.actions import OneCase
from gridduet.features.results.changes.changes import TopicChanges
from gridduet.features.results.metrics import Metric
from gridduet.features.results.statistics import main_kind

NAME = "report"
"""Of the notes that hold the report."""
BESIDE = {"id", "run", "kept"}
"""What a block has besides its content."""
MOST_BLOCKS = 200
MOST_TEXT = 50_000

Kind = Literal["text", "setup", "numbers", "chart", "explanation", "comparison"]
KINDS = {
    "text": "Markdown in `text`",
    "setup": "the inputs: time, demand, technologies and limits",
    "numbers": "costs, prices and demand of the results",
    "chart": "a chart of a statistic, with the arguments of show_statistics",
    "explanation": "what drives a result, as explain_result says it",
    "comparison": "what differs between two scenarios, periods or open networks, and "
    "why, as explain_changes says it. With another network it stays as it is now, "
    "because the file has only one",
}
ReportChart = Literal["bars", "time", "duration", "days", "table"]


class BlockContent(BaseModel):
    """What a block shows. Each kind has only some of these."""

    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, Field(max_length=300)] = ""
    text: Annotated[
        str,
        Field(max_length=MOST_TEXT, description="Of another kind: a note below it"),
    ] = ""
    components: Annotated[
        list[Shown] | None,
        Field(
            description="For numbers, chart and explanation: only these, by default "
            "the whole network"
        ),
    ] = None
    snapshot: Annotated[
        Annotated[int, Field(ge=0)] | Literal["highest_price"] | None,
        Field(
            description="For explanation: number of a snapshot, or highest_price for "
            "the one where each run has it. By default the whole period"
        ),
    ] = None
    metric: Annotated[
        Metric | None, Field(description="For chart, and needed there")
    ] = None
    chart: ReportChart = "bars"
    group_by: str | None = None
    split_by: Annotated[str | None, Field(description="Only for bars and table")] = None
    where: Annotated[
        dict[str, list[str]] | None,
        Field(
            description="As in get_analysis. Name one `bus_carrier` for energy, "
            "because different ones are added up"
        ),
    ] = None
    cases: Annotated[
        Cases | None,
        Field(description="For chart. By default the scenario and period shown now"),
    ] = None
    part: Annotated[
        str | None, Field(description="Only for days, as in show_statistics")
    ] = None
    before: Annotated[
        OneCase | None,
        Field(description="For comparison. The defaults are those of explain_changes"),
    ] = None
    after: OneCase | None = None


class NewBlock(BlockContent):
    kind: Kind = Field(
        description="; ".join(f"{kind}: {text}" for kind, text in KINDS.items())
    )


class BlockChange(BlockContent):
    """What is not given stays."""

    id: str


class Kept(BaseModel):
    """What a comparison with another network said when it was made."""

    networks: tuple[str, str]
    """The names of both, before and after."""
    own: Literal[0, 1]
    """Which of them has the report."""
    runs: tuple[str | None, str | None]
    topics: list[TopicChanges]
    note: str


class KeptChanges(TypedDict):
    networks: tuple[str, str]
    own: Literal[0, 1]
    topics: list[TopicChanges]
    note: str
    is_outdated: bool
    """One of both has run since. Give `before` and `after` again to renew it."""


class Block(TypedDict):
    id: str
    kind: Kind
    title: str
    text: str
    components: list[Shown] | None
    snapshot: int | Literal["highest_price"] | None
    at: int | None
    """The number of that snapshot in the last run."""
    metric: Metric | None
    chart: ReportChart
    group_by: str | None
    split_by: str | None
    where: dict[str, list[str]] | None
    cases: ShownCases | None
    part: str | None
    before: OneCase | None
    after: OneCase | None
    kept: KeptChanges | None
    """Of a comparison with another network. `before` and `after` do not name it."""
    is_stale: bool
    """The text has numbers and was written for an earlier run. Check it."""


class Report(TypedDict):
    title: str
    blocks: list[Block]
    can_undo: bool
    notes_id: int
    """As in get_state: the version that this is."""


def stored(s: Session) -> dict[str, Any] | None:
    """The report as the file has it, which may come from anywhere."""
    found = s.notes.get(NAME)
    if not isinstance(found, dict) or not isinstance(found.get("blocks"), list):
        return None
    blocks: list[dict[str, Any]] = []
    ids: set[str] = set()
    for i, block in enumerate(found["blocks"]):
        if not isinstance(block, dict):
            continue
        content = {k: v for k, v in block.items() if k not in BESIDE}
        kept = block.get("kept")
        try:
            known = NewBlock.model_validate(content).model_dump()
            known["kept"] = kept and Kept.model_validate(kept).model_dump()
        except ValueError:
            # For example of a later version. The others are still worth something.
            continue
        run = block.get("run")
        # The same at each reading, as long as nobody changes the report.
        id_ = str(block.get("id") or f"block-{i}")
        while id_ in ids:
            id_ += f"-{i}"
        ids.add(id_)
        blocks.append(known | {"id": id_, "run": run if isinstance(run, str) else None})
    return {"title": str(found.get("title", "")), "blocks": blocks}


def new_id() -> str:
    return uuid4().hex[:6]


def run_of(document: Document) -> str | None:
    return None if document.solved is None else document.run_key


def current_run(s: Session) -> str | None:
    return run_of(s.document)


def read_kept(s: Session, kept: dict[str, Any] | None) -> KeptChanges | None:
    if kept is None:
        return None
    own, runs, networks = kept["own"], kept["runs"], kept["networks"]
    other = 1 - own
    # Ids are gone with the session, so the other one counts if it is open by its name.
    others = [
        s.require_network(id_)
        for id_, name in s.names().items()
        if name == networks[other] and id_ != s.document.id
    ]
    is_outdated = runs[own] != current_run(s) or any(
        run_of(document) != runs[other] for document in others
    )
    return {
        "networks": networks,
        "own": own,
        "topics": kept["topics"],
        "note": kept["note"],
        "is_outdated": is_outdated,
    }


def is_stale(block: dict[str, Any], run: str | None) -> bool:
    return block["run"] != run and re.search(r"\d", block["text"]) is not None


def highest_price(results: pypsa.Network) -> int | None:
    """Where the main kind of bus has it, such as the power grid."""
    prices = results.c.buses.dynamic["marginal_price"]
    buses = results.buses.index[results.buses.carrier == main_kind(results)]
    prices = prices[prices.columns.intersection(buses)]
    if prices.empty or prices.isna().to_numpy().all():
        return None
    return int(np.nanargmax(prices.mean(axis=1).to_numpy()))


def moment(s: Session, block: dict[str, Any]) -> int | None:
    snapshot = block["snapshot"]
    if snapshot != "highest_price":
        return cast(int | None, snapshot)
    return None if s.results is None else highest_price(s.results)


def read(s: Session) -> Report | None:
    found = stored(s)
    if found is None:
        return None
    run = current_run(s)
    blocks = [
        cast(
            Block,
            {k: v for k, v in block.items() if k != "run"}
            | {
                "at": moment(s, block),
                "is_stale": is_stale(block, run),
                "kept": read_kept(s, block["kept"]),
            },
        )
        for block in found["blocks"]
    ]
    return {
        "title": found["title"],
        "blocks": blocks,
        "can_undo": bool(s.note_steps.get(NAME)),
        "notes_id": s.notes_id,
    }


def write(s: Session, title: str, blocks: list[dict[str, Any]]) -> None:
    if len(blocks) > MOST_BLOCKS:
        raise ActionError(f"A report has at most {MOST_BLOCKS} blocks.")
    s.note(NAME, {"title": title, "blocks": blocks})
