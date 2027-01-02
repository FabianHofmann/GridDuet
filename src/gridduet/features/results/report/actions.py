"""Write a report together: the human and the agent edit the same one."""

from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError

from gridduet.core import parts, recipe, registry, settings
from gridduet.core.grid import ActionError
from gridduet.core.parts import Cases
from gridduet.core.registry import action
from gridduet.core.session import Session, ViewRequest
from gridduet.features.results.actions import (
    require_all,
    require_moment,
    select_shown,
    show_overview,
    show_statistics,
)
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
from gridduet.features.results.report.numbering import end_of
from gridduet.features.results.report.report import Report
from gridduet.features.results.report.setup import SetupSummary, summarize
from gridduet.features.results.statistics import main_kind

ONLY_CHART = (
    "metric",
    "group_by",
    "split_by",
    "where",
    "cases",
    "in_groups",
    "per",
    "most",
    "lines",
    "lines_by",
    "second",
    "part",
)


@action(tell=without_drawing)
def get_setup_summary(s: Session) -> SetupSummary:
    """Sum up the inputs: time, demand, technologies with their costs, and limits."""
    sources = [part["source"] for part in recipe.read(s.network).values()]
    inputs = settings.optimized(s.period_inputs)
    return summarize(inputs, s.state_id, s.inputs, sources)


def tell_report(s: Session, answer: Any) -> Any:
    """Each kind of block has only some of the fields."""
    if answer is None:
        found = elsewhere(s)
        return {"note": found} if found else None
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
        found = elsewhere(s)
        return {"note": found} if found else None
    kept = ("id", "label", "kind", "title", "is_stale", "broken")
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


def require_words(block: dict[str, Any]) -> None:
    if block["kind"] == "text" and not block["text"].strip():
        raise ActionError("A text needs `text`.")
    if block["kind"] == "section":
        if not block["title"].strip():
            raise ActionError("A section needs a `title`.")
        if block["text"]:
            raise ActionError("A section has only a `title`. Add a text after it.")


def require_width(block: dict[str, Any]) -> None:
    if block["kind"] == "section" and block["width"] is not None:
        raise ActionError("A section has the whole `width`.")


def check(s: Session, block: dict[str, Any], known: KeptChart | None = None) -> None:
    """Say what is wrong with a block before the human sees it.

    `known` is what a chart has kept, if it compares the same as before.
    """
    kind = block["kind"]
    require_words(block)
    if kind != "section" and block["level"] is not None:
        raise ActionError("`level` is only for a section.")
    require_width(block)
    if kind in {"section", "text", "setup", "comparison"} and block["components"]:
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
        "id": content.id or new_id(),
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


def elsewhere(s: Session) -> str:
    """Says which other open networks have a report. Each has its own."""
    ids = [d.id for d in s.documents if reports.NAME in d.notes]
    names = [f"'{s.names()[id_]}' (network {id_})" for id_ in ids]
    return (
        f"The shown network has no report, but {' and '.join(names)} "
        f"{'has' if len(names) == 1 else 'have'} one. Show that one with show_cases."
        if names
        else ""
    )


def require_report(s: Session) -> dict[str, Any]:
    found = reports.stored(s)
    if found is None:
        raise ActionError(
            elsewhere(s) or "There is no report yet. Call start_report first."
        )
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
    section: Annotated[
        str | None,
        Field(description="Id of the section at whose end to add, not a `position`"),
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
    not change. Sections, figures and tables get their numbers by themselves, as
    `label`. To name one in a text, give it an `id` and write `[@id]`. `broken` lists
    references without a target.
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
        require_width(block)
        if not given.keys() <= {"title", "text", "width"}:
            content = {k: v for k, v in block.items() if k not in reports.BESIDE}
            if block["kind"] == "chart":
                if block["kept"] is None and not given.keys() & {"cases", "chart"}:
                    new = charts.with_own_years(s, NewBlock.model_validate(content))
                    content = new.model_dump()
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
        else:
            require_words(block)
        if "text" in given:
            block["run"] = reports.current_run(s)
    for id_ in renew or []:
        known[id_] |= renewed(s, known[id_])
    blocks = [block for block in blocks if block["id"] not in set(remove or [])]
    if order is not None:
        if sorted(order) != sorted(block["id"] for block in blocks):
            raise ActionError("`order` must have each block that stays once.")
        blocks = [known[id_] for id_ in order]
    used, news = {block["id"] for block in blocks}, []
    for new in add or []:
        if new.id in used:
            raise ActionError(f"There is a block '{new.id}' already.")
        used |= {new.id} - {None}
        check(s, new.model_dump())
        news.append(as_block(s, new))
    at = len(blocks) if position is None else position
    if section is not None:
        if position is not None:
            raise ActionError("Give `section` or `position`, not both.")
        if not any(b["id"] == section and b["kind"] == "section" for b in blocks):
            raise ActionError(f"There is no section '{section}'. See get_report.")
        at = end_of(section, blocks)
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


def name_block(s: Session, id: str, in_analyze: bool = False) -> str:
    found = reports.read(s)
    blocks = found["blocks"] if found else []
    block = next((b for b in blocks if b["id"] == id), None)
    name = (block["label"] or block["title"] or block["kind"]) if block else id
    return f"Open {name} of the report{' in Analyze' if in_analyze else ''}"


@action(summary=name_block)
def show_report_block(
    s: Session,
    id: Annotated[str, Field(description="Of a block, see get_report")],
    in_analyze: Annotated[
        bool,
        Field(
            description="Open what a chart, numbers or an explanation shows in the "
            "live views instead, with its networks, runs and selection, to look closer "
            "or to try another version. Then change the block with `change` of "
            "edit_report, or add a new one"
        ),
    ] = False,
) -> ViewRequest:
    """Go to a block of the report, or open it in Analyze."""
    found = require_report(s)
    block = next((b for b in found["blocks"] if b["id"] == id), None)
    if block is None:
        raise ActionError(f"There is no block '{id}'. See get_report.")
    if in_analyze:
        open_in_analyze(s, block)
    return s.show("show_report_block", id=id, in_analyze=in_analyze)


def open_in_analyze(s: Session, block: dict[str, Any]) -> None:
    """Show the same in the live views."""
    content = NewBlock.model_validate(
        {k: v for k, v in block.items() if k not in reports.BESIDE}
    )
    if content.kind in {"numbers", "explanation"}:
        explained = True if content.kind == "explanation" else None
        moment = reports.moment(s, block)
        show_overview(s, content.components or [], snapshot=moment, explained=explained)
        return
    if content.kind != "chart":
        raise ActionError("Only a chart, numbers or an explanation opens in Analyze.")
    known = KeptChart.model_validate(block["kept"]) if block["kept"] else None
    before = (s.cases, s.scenario, s.period, s.chosen, s.charted)
    try:
        open_chart(s, content, known)
    except ActionError:
        s.cases, s.scenario, s.period, s.chosen, s.charted = before
        raise


def open_chart(s: Session, content: NewBlock, known: KeptChart | None) -> None:
    own = s.document.id
    if known is None:
        content = charts.with_own_years(s, content)
    cases = charts.to_keep(s, content, known)
    if cases is None:
        # It shows the run that all views show.
        shown = s.shown_run(s.document)
        cases = (content.cases or Cases()).model_copy(
            update={"runs": [] if shown is None else [shown]}
        )
        if content.chart == "years":
            # Several years are a choice, so that no other network joins them.
            years = [each["year"] for each in parts.periods(s.document.network)]
            cases.periods = cases.periods if len(cases.periods) > 1 else years
    if cases.networks and own not in cases.networks:
        name = s.names()[cases.networks[0]]
        raise ActionError(
            f"This is about {name} and not about this network. Go there to look closer."
        )
    # The first one is shown, and the report belongs to it.
    networks = [own, *(id_ for id_ in cases.networks if id_ != own)]
    show_cases = registry.ACTIONS["show_cases"].run
    show_cases(s, **cases.model_dump() | {"networks": networks})
    if content.in_groups:
        s.choose(labels=[(ref.group, ref.label) for ref in content.in_groups])
    else:
        select_shown(s, content.components or [])
    assert content.metric is not None
    show_statistics(
        s,
        content.metric,
        content.chart,
        content.group_by,
        content.split_by,
        content.where,
        per=content.per,
        most=content.most,
        lines=content.lines,
        lines_by=content.lines_by,
        second=content.second,
        part=content.part,
    )
