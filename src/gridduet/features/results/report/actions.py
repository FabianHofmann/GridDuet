"""Write a report together: the human and the agent edit the same one."""

from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError

from gridduet.core import settings
from gridduet.core.grid import ActionError
from gridduet.core.registry import action
from gridduet.core.session import Session, ViewRequest
from gridduet.features.results.actions import require_all, require_moment
from gridduet.features.results.changes.actions import (
    OneCase,
    both_cases,
    explain_changes,
)
from gridduet.features.results.painting import without_drawing
from gridduet.features.results.report import charts
from gridduet.features.results.report import report as reports
from gridduet.features.results.report.blocks import BlockChange, NewBlock
from gridduet.features.results.report.charts import ChartAnswer, KeptChart
from gridduet.features.results.report.kept import (
    KeptComparison,
    new_id,
    own_results,
    require,
    uses_batch,
)
from gridduet.features.results.report.report import Report
from gridduet.features.results.report.setup import SetupSummary, summarize
from gridduet.features.results.statistics import main_kind

ONLY_CHART = ("metric", "group_by", "split_by", "where", "cases", "in_groups", "part")


@action(tell=without_drawing)
def get_setup_summary(s: Session) -> SetupSummary:
    """Sum up the inputs: time, demand, technologies with their costs, and limits."""
    return summarize(settings.optimized(s.period_inputs), s.state_id, s.inputs)


def tell_report(s: Session, answer: Any) -> Any:
    """Each kind of block has only some of the fields."""
    if answer is None:
        return None
    blocks = [
        {
            key: value
            for key, value in block.items()
            if value is not None and not (key == "chart" and block["kind"] != "chart")
        }
        for block in answer["blocks"]
    ]
    return {**answer, "blocks": blocks}


def tell_blocks(s: Session, answer: Any) -> Any:
    """After a change, the agent needs the new ids, and not its own text once more. It
    also needs to know what is still old."""
    if answer is None:
        return None
    kept = ("id", "kind", "title", "is_stale")
    blocks = [
        {key: block[key] for key in kept}
        | {
            name: {key: block[name][key] for key in ("is_outdated", "missing")}
            for name in ("kept", "kept_chart")
            if block[name] and (block[name]["is_outdated"] or block[name]["missing"])
        }
        for block in answer["blocks"]
    ]
    return {"title": answer["title"], "blocks": blocks}


@action(tell=tell_report)
def get_report(
    s: Session,
    numbers_of: Annotated[
        str | None, Field(description="The id of a block with `kept_chart`")
    ] = None,
) -> Report | None:
    """Read the report that the human sees in the panel `report`. None without one.

    `is_stale` marks text with numbers that was not written for the last run: compare it
    with the results and change it. All else follows the last run, except for charts and
    comparisons that are about other networks or runs. These keep their numbers, and
    `kept_chart` or `kept` say so. If one `is_outdated`, renew it with `renew` of
    edit_report, after you have done what `missing` says. `numbers_of` adds the kept
    numbers of one chart as `numbers`. For any other chart, use get_analysis or
    get_analysis_over_time.
    """
    if numbers_of is None:
        return reports.read(s)
    numbers = kept_numbers(s, numbers_of)
    report = reports.read(s)
    assert report is not None
    return {**report, "numbers": numbers}


def kept_numbers(s: Session, id_: str) -> ChartAnswer:
    """Those of when the chart was made or renewed."""
    found = reports.stored(s) or {"blocks": []}
    block = next((b for b in found["blocks"] if b["id"] == id_), None)
    if block is None:
        raise ActionError(f"There is no block '{id_}'. See get_report.")
    if block["kind"] != "chart" or block["kept"] is None:
        raise ActionError(f"The block '{id_}' keeps no chart. It follows each run.")
    try:
        return charts.ANSWER.validate_python(block["kept"]["answer"])
    except ValidationError as error:
        raise ActionError("Its numbers in the file are damaged.") from error


def require_text(block: dict[str, Any]) -> None:
    if not block["text"].strip():
        raise ActionError("A text needs `text`.")


def check(s: Session, block: dict[str, Any], known: KeptChart | None = None) -> None:
    """Say what is wrong with a block before the human sees it.

    `known` is what a chart has kept, if it compares the same as before.
    """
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
    require_all(s, content.components)
    if kind == "chart":
        charts.check(s, content, charts.to_keep(s, content, known))
    elif kind in {"numbers", "explanation"} and s.results is None:
        raise ActionError("There are no results yet. Call optimize first.")
    elif kind == "explanation" and s.results is not None:
        require_moment(s.results, reports.moment(s, block))


def as_block(s: Session, content: NewBlock) -> dict[str, Any]:
    block = content.model_dump() | {
        "id": new_id(),
        "run": reports.current_run(s),
        "kept": None,
    }
    if content.kind == "comparison":
        block |= settle(s, content.before, content.after)
    if content.kind == "chart":
        block |= charts.settle(s, content)
    return block


def settle(s: Session, before: OneCase | None, after: OneCase | None) -> dict[str, Any]:
    """Which cases a comparison has, and what it says if it is about another network or
    about runs, which may be gone later."""
    first, second, _ = both_cases(s, before, after)
    own = s.document.id
    documents = [s.require_network(case.network or 0) for case in (first, second)]
    is_other = first.network != second.network
    is_run = any(
        given is not None and given.run is not None and uses_batch(document, [case.run])
        for given, case, document in zip(
            (before, after), (first, second), documents, strict=True
        )
    )
    if own not in {first.network, second.network}:
        raise ActionError(
            "One of both has to be in the network that has this report, "
            f"'{s.names()[own]}'."
        )
    is_kept = is_other or is_run or first.run != second.run
    # Ids are gone with the session. The report is always about its own network.
    found: dict[str, Any] = {"kept": None}
    for key, case, document in zip(
        ("before", "after"), (first, second), documents, strict=True
    ):
        # Two runs are told by their names, also if one is that of the network itself.
        is_named = is_kept and (not is_other or uses_batch(document, [case.run]))
        run = case.run if is_named else None
        found[key] = case.model_dump() | {"network": None, "run": run}
    if is_kept:
        said = explain_changes(s, first, second, limit=1)
        kept = reports.keep(s, (first, second), said)
        found["kept"] = kept.model_dump(mode="json")
    return found


def renewed(s: Session, block: dict[str, Any]) -> dict[str, Any]:
    """What a block says now about the same networks and runs."""
    if block["kept"] is None:
        raise ActionError(
            f"The block '{block['id']}' keeps no numbers, so there is nothing to renew."
        )
    content = {k: v for k, v in block.items() if k not in reports.BESIDE}
    if block["kind"] == "chart":
        known = KeptChart.model_validate(block["kept"])
        check(s, content, known)
        return charts.settle(s, NewBlock.model_validate(content), known)
    ids = require(s, KeptComparison.model_validate(block["kept"]))
    sides = []
    for key, id_ in zip(("before", "after"), ids, strict=True):
        case = OneCase.model_validate(block[key]).model_copy(update={"network": id_})
        sides.append(case)
    with own_results(s):
        return settle(s, *sides)


def require_report(s: Session) -> dict[str, Any]:
    found = reports.stored(s)
    if found is None:
        raise ActionError("There is no report yet. Call start_report first.")
    return found


def answer(s: Session) -> Report:
    found = reports.read(s)
    assert found is not None
    return found


@action(
    summary=lambda s, template="summary", **_: f"Start a report ({template})",
    tell=tell_blocks,
)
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
    renew: list[str] | None = None,
    **_: object,
) -> str:
    parts = [
        f"{word} {len(blocks)}"
        for word, blocks in (
            ("add", add),
            ("change", change),
            ("remove", remove),
            ("renew", renew),
        )
        if blocks
    ]
    return f"Edit the report{': ' if parts else ''}{', '.join(parts)}"


@action(summary=name_edit, tell=tell_blocks)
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
    renew: Annotated[
        list[str] | None,
        Field(
            description="Ids of blocks with `kept` or `kept_chart`, to give them the "
            "numbers that the same networks and runs have now"
        ),
    ] = None,
    order: Annotated[
        list[str] | None,
        Field(description="Ids of all blocks that stay, in their new order"),
    ] = None,
) -> Report:
    """Change the report. This takes effect at once, also in preview.

    It starts an empty report if there is none. A chart keeps what to show and not the
    numbers, so it follows each run. Only one that compares networks or runs keeps its
    numbers, for example with the chart `runs` for a sensitivity. Write numbers into
    text only where they matter, because they do not follow. The network itself does
    not change.
    """
    found = reports.stored(s) or {"title": s.network.name, "blocks": []}
    blocks: list[dict[str, Any]] = found["blocks"]
    known = {block["id"]: block for block in blocks}
    changed = {item.id for item in change or []}
    for id_ in [*changed, *(remove or []), *(renew or [])]:
        if id_ not in known:
            raise ActionError(f"There is no block '{id_}'. See get_report.")
    for item in change or []:
        block = known[item.id]
        given = item.model_dump(include=item.model_fields_set - {"id"})
        if "components" in given:
            # Those groups were what was selected before.
            given = {"in_groups": None} | given
        block |= given
        # What it shows may be gone, but its text can still be corrected.
        if not given.keys() <= {"title", "text"}:
            content = {k: v for k, v in block.items() if k not in reports.BESIDE}
            if block["kind"] == "chart":
                is_same = block["kept"] is not None and "cases" not in given
                was = KeptChart.model_validate(block["kept"]) if is_same else None
                check(s, content, was)
                block |= charts.settle(s, NewBlock.model_validate(content), was)
            else:
                check(s, content)
            if block["kind"] == "comparison" and given.keys() & {"before", "after"}:
                # The block does not say in which network the other case is.
                sides = [item.before, item.after]
                marks = block["kept"]["marks"] if block["kept"] else []
                if not all(one["is_own"] for one in marks) and any(
                    side is None or side.network is None for side in sides
                ):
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
    for id_ in renew or []:
        known[id_] |= renewed(s, known[id_])
    blocks = [block for block in blocks if block["id"] not in set(remove or [])]
    if order is not None:
        if sorted(order) != sorted(block["id"] for block in blocks):
            raise ActionError("`order` must have each block that stays once.")
        blocks = [known[id_] for id_ in order]
    news = []
    for new in add or []:
        check(s, new.model_dump())
        news.append(as_block(s, new))
    at = len(blocks) if position is None else position
    blocks = [*blocks[:at], *news, *blocks[at:]]
    reports.write(s, found["title"] if title is None else title, blocks)
    return answer(s)


@action(
    summary=lambda s: "Undo the last change of the report",
    tell=tell_blocks,
)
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
