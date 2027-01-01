"""A report about the network: blocks of text, numbers, charts and explanations.

Blocks keep what to show and not the numbers, so that they always have those of the last
run. Only what is written as text can be left behind, and says so. So does what is about
other networks or runs, which may be gone: it keeps its numbers, see `kept.py`.
"""

import re
from typing import Any, Literal, TypedDict, cast

import numpy as np
import pypsa

from gridduet.core.batch import PROCESS
from gridduet.core.grid import ActionError
from gridduet.core.parts import ShownCases
from gridduet.core.refs import GroupRef, Shown
from gridduet.core.session import Session
from gridduet.features.results.changes.actions import OneCase
from gridduet.features.results.changes.changes import Changes, TopicChanges
from gridduet.features.results.map_lines import LineValue
from gridduet.features.results.metrics import Metric
from gridduet.features.results.relative import Per
from gridduet.features.results.report import charts
from gridduet.features.results.report.blocks import Kind, NewBlock, ReportChart
from gridduet.features.results.report.charts import (
    ChartAnswer,
    ChartFreshness,
    KeptChart,
)
from gridduet.features.results.report.kept import (
    Freshness,
    Kept,
    KeptComparison,
    freshness,
    mark,
    run_of,
    uses_batch,
)
from gridduet.features.results.report.numbering import REFERENCE, broken, labels
from gridduet.features.results.statistics import main_kind

NAME = "report"
"""Of the notes that hold the report."""
BESIDE = {"id", "run", "kept"}
"""What a block has besides its content."""
MOST_BLOCKS = 200
NEWER = {"level", "per", "most", "lines", "lines_by", "second", "width"}

KEPT: dict[str, type[Kept]] = {"comparison": KeptComparison, "chart": KeptChart}


class KeptChanges(Freshness):
    """`networks` and `ids` are those before and after."""

    topics: list[TopicChanges]
    note: str


class Block(TypedDict):
    id: str
    kind: Kind
    title: str
    label: str
    """Such as `Figure 3` or `Section 2.1`. Empty if it has no number."""
    level: Literal[1, 2] | None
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
    in_groups: list[GroupRef] | None
    per: Per | None
    most: int | None
    lines: LineValue | None
    lines_by: str | None
    second: Metric | None
    part: str | None
    width: Literal["half"] | None
    before: OneCase | None
    after: OneCase | None
    kept: KeptChanges | None
    """Of a comparison with another network or a run. `before` and `after` do not name
    the network."""
    kept_chart: ChartFreshness | None
    """Of a chart that compares networks or runs. `cases` does not name the networks.
    `numbers_of` of get_report has its numbers."""
    is_stale: bool
    """The text has numbers and was written for an earlier run. Check it."""
    broken: list[str]
    """What `[@id]` in the text refers to and has no number."""


class Report(TypedDict):
    title: str
    blocks: list[Block]
    can_undo: bool
    notes_id: int
    """As in get_state: the version that this is."""
    numbers: ChartAnswer | None
    """Of the chart that `numbers_of` of get_report asked for."""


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
            model = KEPT.get(known["kind"])
            known["kept"] = None
            if model is not None and kept is not None:
                known["kept"] = model.model_validate(kept).model_dump()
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


def current_run(s: Session) -> str | None:
    """Of the results that the report shows, like all views."""
    document, shown = s.document, s.shown_run(s.document)
    if shown is None or document.batch is None:
        return run_of(document)
    if shown == document.own_run:
        # A file has only its runs if the network has changed since.
        return run_of(document) or document.batch.run_key
    return f"{document.batch.results_key}: {document.batch.key} {shown}"


def keep(s: Session, cases: tuple[OneCase, OneCase], said: Changes) -> KeptComparison:
    """What two cases differ in now."""
    marks = []
    for case in cases:
        document = s.require_network(case.network or 0)
        is_run = uses_batch(document, [case.run])
        marks.append(mark(s, document, "runs" if is_run else "results"))
    return KeptComparison(
        process=PROCESS, marks=marks, topics=said["topics"], note=said["note"]
    )


def read_kept(s: Session, stored: dict[str, Any] | None) -> KeptChanges | None:
    if stored is None:
        return None
    kept = KeptComparison.model_validate(stored)
    return {**freshness(s, kept), "topics": kept.topics, "note": kept.note}


def is_stale(block: dict[str, Any], run: str | None) -> bool:
    text = REFERENCE.sub("", block["text"])
    return block["run"] != run and re.search(r"\d", text) is not None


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
    numbers = labels(found["blocks"])
    blocks = [
        cast(
            Block,
            {k: v for k, v in block.items() if k != "run"}
            | {
                "at": moment(s, block),
                "label": numbers.get(block["id"], ""),
                "is_stale": is_stale(block, run),
                "broken": broken(block["text"], numbers),
                "kept": read_kept(s, None if is_chart else block["kept"]),
                "kept_chart": charts.read(s, block["kept"] if is_chart else None),
            },
        )
        for block in found["blocks"]
        for is_chart in [block["kind"] == "chart"]
    ]
    return {
        "title": found["title"],
        "blocks": blocks,
        "can_undo": bool(s.note_steps.get(NAME)),
        "notes_id": s.notes_id,
        "numbers": None,
    }


def write(s: Session, title: str, blocks: list[dict[str, Any]]) -> None:
    if len(blocks) > MOST_BLOCKS:
        raise ActionError(f"A report has at most {MOST_BLOCKS} blocks.")
    # An older version leaves out a block that has a field which it does not know.
    kept = [
        {k: v for k, v in block.items() if k not in NEWER or v is not None}
        for block in blocks
    ]
    s.note(NAME, {"title": title, "blocks": kept})
