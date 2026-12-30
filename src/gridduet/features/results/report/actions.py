"""Write a report together: the human and the agent edit the same one."""

from typing import Annotated, Any, Literal

from pydantic import Field

from gridduet.core import settings
from gridduet.core.grid import ActionError
from gridduet.core.parts import Cases
from gridduet.core.registry import action
from gridduet.core.session import Session, ViewRequest
from gridduet.features.results.actions import check_chart, require_all, require_moment
from gridduet.features.results.changes.actions import (
    OneCase,
    both_cases,
    explain_changes,
)
from gridduet.features.results.report import report as reports
from gridduet.features.results.report.report import (
    BlockChange,
    NewBlock,
    Report,
)
from gridduet.features.results.report.setup import SetupSummary, summarize
from gridduet.features.results.statistics import main_kind

NO_RUNS = (
    "A report cannot compare the runs of a sensitivity or workflow, because the next "
    "one replaces them. "
    "Open a run as a network of its own with duplicate_network, and compare with that."
)
ONLY_CHART = ("metric", "group_by", "split_by", "where", "cases", "part")


@action()
def get_setup_summary(s: Session) -> SetupSummary:
    """Sum up the inputs: time, demand, technologies with their costs, and limits."""
    return summarize(settings.optimized(s.period_inputs), s.state_id, s.inputs)


@action()
def get_report(s: Session) -> Report | None:
    """Read the report that the human sees in the panel `report`. None without one.

    `is_stale` marks text with numbers that was not written for the last run: compare it
    with the results and change it. Charts, numbers and explanations always follow the
    last run, and so does a comparison within the network. One with another network has
    what it said in `kept`. If that `is_outdated`, renew it: change the block with the
    same `before` and `after`, each with the id of its `network`.
    """
    return reports.read(s)


def require_text(block: dict[str, Any]) -> None:
    if not block["text"].strip():
        raise ActionError("A text needs `text`.")


def check(s: Session, block: dict[str, Any]) -> None:
    """Say what is wrong with a block before the human sees it."""
    kind = block["kind"]
    if kind == "text":
        require_text(block)
    if kind in {"text", "setup", "comparison"} and block["components"]:
        raise ActionError(f"`components` is not for {kind}.")
    if kind != "chart":
        given = [name for name in ONLY_CHART if block[name] is not None]
        if given:
            raise ActionError(f"`{given[0]}` is only for a chart.")
    if kind != "comparison" and (block["before"] or block["after"]):
        raise ActionError("`before` and `after` are only for a comparison.")
    if kind != "explanation" and block["snapshot"] is not None:
        raise ActionError("`snapshot` is only for an explanation.")
    content = NewBlock.model_validate(block)
    if content.group_by == "network" or (content.cases and content.cases.networks):
        # Their ids are gone with the session, and the others are not in this file.
        raise ActionError(
            "A chart of a report shows one network. Add a `comparison` with another."
        )
    if content.group_by == "run" or (content.cases and content.cases.runs):
        raise ActionError(NO_RUNS)
    shown = content.components
    require_all(s, shown)
    if kind == "chart":
        if block["metric"] is None:
            raise ActionError("A chart needs a `metric`, as in show_statistics.")
        names = ("metric", "chart", "group_by", "split_by", "where")
        check_chart(
            s,
            shown or [],
            cases=content.cases or Cases(),
            part=block["part"],
            **{name: block[name] for name in names},
        )
    elif kind in {"numbers", "explanation"} and s.results is None:
        raise ActionError("There are no results yet. Call optimize first.")
    elif kind == "explanation" and s.results is not None:
        require_moment(s.results, reports.moment(s, block))


def as_block(s: Session, content: NewBlock) -> dict[str, Any]:
    block = content.model_dump() | {
        "id": reports.new_id(),
        "run": reports.current_run(s),
        "kept": None,
    }
    if content.kind == "comparison":
        block |= settle(s, content.before, content.after)
    return block


def settle(s: Session, before: OneCase | None, after: OneCase | None) -> dict[str, Any]:
    """Which cases a comparison has, and what it says if one is in another network."""
    first, second, _ = both_cases(s, before, after)
    own = s.document.id
    is_kept = first.network != second.network
    if (not is_kept and first.run != second.run) or any(
        case.run != s.require_network(case.network or 0).own_run
        for case in (first, second)
        if is_kept or case in (before, after)
    ):
        raise ActionError(NO_RUNS)
    first, second = (c.model_copy(update={"run": None}) for c in (first, second))
    if own not in {first.network, second.network}:
        raise ActionError(
            "One of both has to be in the network that has this report, "
            f"'{s.names()[own]}'."
        )
    # Ids are gone with the session. The report is always about its own network.
    found: dict[str, Any] = {
        "before": first.model_dump() | {"network": None},
        "after": second.model_dump() | {"network": None},
        "kept": None,
    }
    ids = (first.network or 0, second.network or 0)
    if ids[0] != ids[1]:
        said = explain_changes(s, first, second, limit=1)
        kept = reports.keep(s, 0 if ids[0] == own else 1, ids, said)
        found["kept"] = kept.model_dump(mode="json")
    return found


def require_report(s: Session) -> dict[str, Any]:
    found = reports.stored(s)
    if found is None:
        raise ActionError("There is no report yet. Call start_report first.")
    return found


def answer(s: Session) -> Report:
    found = reports.read(s)
    assert found is not None
    return found


@action(summary=lambda s, template="summary", **_: f"Start a report ({template})")
def start_report(
    s: Session,
    template: Annotated[
        Literal["summary", "empty"],
        Field(
            description="summary: the setup, the main results and what drives them, "
            "without any text"
        ),
    ] = "summary",
    title: str | None = None,
) -> Report:
    """Start a new report in place of the one that is there. undo_report brings it back.

    Then add your text with edit_report: what the question was, what the results say
    about it, and why. Lead with the answer. Do not repeat in words what a chart shows,
    and take reasons from explain_result.
    """
    blocks = template_blocks(s) if template == "summary" else []
    name = title or s.network.name or "Untitled network"
    reports.write(s, name, [as_block(s, block) for block in blocks])
    return answer(s)


def template_blocks(s: Session) -> list[NewBlock]:
    found = [NewBlock(kind="setup", title="Setup")]
    results = s.results
    if results is None:
        charts = {"installed_capacity": "Installed capacity", "demand": "Demand"}
        inputs = [
            NewBlock(kind="chart", title=title, metric=metric)  # type: ignore[arg-type]
            for metric, title in charts.items()
        ]
        return [*found, *(block for block in inputs if fits(s, block))]
    found += [
        NewBlock(kind="numbers", title="Results at a glance"),
        NewBlock(
            kind="chart",
            title="Supply and demand over time",
            metric="energy_balance",
            chart="time",
            where={"bus_carrier": [main_kind(results)]},
        ),
        NewBlock(kind="chart", title="Capacity", metric="capacity"),
        NewBlock(kind="chart", title="Costs", metric="total_cost"),
    ]
    if len(results.snapshots) > 1 and reports.highest_price(results) is not None:
        found += [
            NewBlock(kind="explanation", title="What sets the price"),
            NewBlock(
                kind="explanation",
                title="The highest price",
                snapshot="highest_price",
            ),
        ]
    return [block for block in found if fits(s, block)]


def fits(s: Session, block: NewBlock) -> bool:
    """A template leaves out what the network does not have."""
    try:
        check(s, block.model_dump())
    except ActionError:
        return False
    return True


def name_edit(
    s: Session,
    title: str | None = None,
    add: list[NewBlock] | None = None,
    change: list[BlockChange] | None = None,
    remove: list[str] | None = None,
    **_: object,
) -> str:
    parts = [
        f"{word} {len(blocks)}"
        for word, blocks in (("add", add), ("change", change), ("remove", remove))
        if blocks
    ]
    return f"Edit the report{': ' if parts else ''}{', '.join(parts)}"


@action(summary=name_edit)
def edit_report(
    s: Session,
    title: str | None = None,
    add: list[NewBlock] | None = None,
    position: Annotated[
        int | None,
        Field(
            ge=0,
            description="Number of the block before which to add. By default "
            "at the end",
        ),
    ] = None,
    change: list[BlockChange] | None = None,
    remove: Annotated[list[str] | None, Field(description="Ids of blocks")] = None,
    order: Annotated[
        list[str] | None,
        Field(description="Ids of all blocks that stay, in their new order"),
    ] = None,
) -> Report:
    """Change the report. This takes effect at once, also in preview.

    It starts an empty report if there is none. A chart keeps what to show and not the
    numbers, so it follows each run. Write numbers into text only where they matter,
    because they do not follow. The network itself does not change.
    """
    found = reports.stored(s) or {"title": s.network.name, "blocks": []}
    blocks: list[dict[str, Any]] = found["blocks"]
    known = {block["id"]: block for block in blocks}
    changed = {item.id for item in change or []}
    for id_ in [*changed, *(remove or [])]:
        if id_ not in known:
            raise ActionError(f"There is no block '{id_}'. See get_report.")
    for item in change or []:
        block = known[item.id]
        given = item.model_dump(include=item.model_fields_set - {"id"})
        block |= given
        # What it shows may be gone, but its text can still be corrected.
        if not given.keys() <= {"title", "text"}:
            check(s, {k: v for k, v in block.items() if k not in reports.BESIDE})
            if block["kind"] == "comparison" and given.keys() & {"before", "after"}:
                # The block does not say in which network the other case is.
                sides = [item.before, item.after]
                if block["kept"] and any(x is None or x.network is None for x in sides):
                    raise ActionError(
                        "Give both `before` and `after`, each with its `network`."
                    )
                sides = [
                    OneCase.model_validate(block[key]) if block[key] else None
                    for key in ("before", "after")
                ]
                block |= settle(s, *sides)
        elif block["kind"] == "text":
            require_text(block)
        if "text" in given:
            block["run"] = reports.current_run(s)
    blocks = [block for block in blocks if block["id"] not in set(remove or [])]
    if order is not None:
        if sorted(order) != sorted(block["id"] for block in blocks):
            raise ActionError("`order` must have each block that stays once.")
        blocks = [known[id_] for id_ in order]
    news = []
    for content in add or []:
        check(s, content.model_dump())
        news.append(as_block(s, content))
    at = len(blocks) if position is None else position
    blocks = [*blocks[:at], *news, *blocks[at:]]
    reports.write(s, found["title"] if title is None else title, blocks)
    return answer(s)


@action(summary=lambda s: "Undo the last change of the report")
def undo_report(s: Session) -> Report | None:
    """Take back the last change of the report, of the human or of you."""
    s.undo_note(reports.NAME)
    return reports.read(s)


@action(summary=lambda s, format: f"Save the report as {format}")
def export_report(
    s: Session,
    format: Annotated[
        Literal["html", "pdf"],
        Field(
            description="html: a file that opens in any browser. pdf: opens the print "
            "dialog, where the human can save it as PDF"
        ),
    ] = "html",
) -> ViewRequest:
    """Give the report to the human as a file. Needs the GUI, which draws it."""
    require_report(s)
    return s.show("export_report", format=format)
