"""Links that the agent writes into its answers. Each one opens exactly one view."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import Annotated, Any, Literal, TypedDict, get_args

from pydantic import BaseModel, ConfigDict, Field

from gridduet.core import registry, selection
from gridduet.core.grid import ActionError
from gridduet.core.panels import DRAWN, RESULTS
from gridduet.core.parts import Cases
from gridduet.core.registry import action
from gridduet.core.session import Session, ViewLink

PREFIX = "#view-"
"""The page opens a link that starts with this in the app, and not in a browser."""

ViewName = Literal[
    "show_overview",
    "show_statistics",
    "show_shapes",
    "show_changes",
    "show_table",
    "show_time_series",
    "show_optimization",
    "open_panel",
    "look_at",
    "select",
    "show_cases",
]
"""Actions that change nothing but what the human sees."""
VIEWS: tuple[str, ...] = get_args(ViewName)
PICKED: tuple[Literal["selected_groups", "selected_components"], ...] = (
    "selected_groups",
    "selected_components",
)


class ViewStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: ViewName
    arguments: Annotated[
        dict[str, Any], Field(description="The same as when you call that tool")
    ] = {}


class NewLink(TypedDict):
    link: str
    shows: str


class OpenedLink(TypedDict):
    shows: str
    network: int
    """The one that is shown now."""


@contextmanager
def back_after(s: Session, always: bool) -> Iterator[None]:
    """Bring back what the views show, or only do so after an error."""
    document, chosen, charted = s.document, s.chosen, s.charted
    cases, scenario, period = s.cases, s.scenario, s.period
    requests = list(s.view_requests)
    results = [(each, each.results_id) for each in s.documents]
    is_done = False
    try:
        yield
        is_done = True
    finally:
        if always or not is_done:
            s.document, s.chosen, s.charted = document, chosen, charted
            s.cases, s.scenario, s.period = cases, scenario, period
            s.view_requests.clear()
            s.view_requests.extend(requests)
            for each, results_id in results:
                each.results_id = results_id


def existing(
    s: Session, cases: Cases, scenario: str | None, period: int | None
) -> tuple[Cases, str | None, int | None]:
    """What there still is of these choices, in the inputs or in any results."""
    ids = cases.networks or [s.document.id]
    documents = [d for d in s.documents if d.id in ids]
    runs = {name for d in documents for name in d.runs}
    networks = [
        n
        for d in documents
        for n in (d.network, d.solved, *d.runs.values())
        if n is not None
    ]
    scenarios = {x for n in networks if n.has_scenarios for x in n.scenarios}
    periods = {x for n in networks if n.has_periods for x in n.periods}
    known = {d.id for d in documents}
    found = cases.model_copy(
        update={
            "networks": [i for i in cases.networks if i in known],
            "runs": [name for name in cases.runs if name in runs],
            "scenarios": [name for name in cases.scenarios if name in scenarios],
            "expected": cases.expected and bool(scenarios),
            "periods": [year for year in cases.periods if year in periods],
            "total": cases.total and bool(periods),
            "reference": cases.reference if cases.reference in known else None,
        }
    )
    return (
        found,
        scenario if scenario in scenarios else None,
        period if period in periods else None,
    )


def shows_results(step: ViewStep) -> bool:
    """Whether it depends on the cases and on what is selected."""
    if step.action == "open_panel":
        return step.arguments.get("panel") in RESULTS | DRAWN | {"input_statistics"}
    return step.action in {"show_overview", "show_statistics", "show_changes"}


def selects(step: ViewStep) -> bool:
    """Whether what was selected before makes no difference from here on."""
    if step.action == "select":
        has_mode = step.arguments.get("mode", "replace") == "replace"
        return has_mode and not step.arguments.get("keep_charts")
    has_own = step.arguments.get("components") is not None
    return has_own and step.action in {"show_overview", "show_statistics"}


def needs_selection(steps: list[ViewStep]) -> bool:
    for step in steps:
        if selects(step):
            return False
        if step.action == "select" or shows_results(step):
            return True
    return False


def as_now(s: Session, steps: list[ViewStep]) -> ViewLink:
    """A link that keeps what the views show now, for all that the steps leave out."""
    cases, solved, network = s.cases, s.shown_solved(s.document), s.network
    if not cases.runs and (run := s.shown_run(s.document)) is not None:
        cases = cases.model_copy(update={"runs": [run]})
    scenario, period = s.shown_in(network)
    if solved is not None:
        # They can still have what an undo has taken out of the inputs.
        of_results = s.shown_in(solved)
        scenario, period = scenario or of_results[0], period or of_results[1]
    cases, scenario, period = existing(s, cases, scenario, period)
    return ViewLink(
        steps=[step.model_dump() for step in steps],
        network=s.document.id,
        cases=cases,
        scenario=scenario,
        period=period,
        chosen=selection.follow(network, s.chosen),
        charted=s.charted and selection.follow(network, s.charted),
    )


def bring_back(s: Session, link: ViewLink) -> None:
    """Show the network, the cases and the selection of a link.

    What no longer exists is an error only if the link shows something of it.
    """
    steps = [ViewStep.model_validate(step) for step in link.steps]
    wanted = link.cases, link.scenario, link.period
    before = s.scenario, s.period, [s.shown_run(d) for d in s.documents]
    s.document = s.require_network(link.network)
    found = existing(s, *wanted)
    if found != wanted and any(map(shows_results, steps)):
        raise ActionError(
            "A network, run, scenario or period that it shows is not there any more."
        )
    s.cases, s.scenario, s.period = found
    if (s.scenario, s.period, [s.shown_run(d) for d in s.documents]) != before:
        s.forget_shown_results()
    s.chosen = selection.follow(s.network, link.chosen)
    s.charted = link.charted and selection.follow(s.network, link.charted)
    if not needs_selection(steps):
        return
    for old, new in ((link.chosen, s.chosen), (link.charted, s.charted)):
        if old and new and any(old[key] != new[key] for key in PICKED):
            raise ActionError("Something that it shows is not in the network any more.")


def follow(s: Session, link: ViewLink) -> str:
    """Do what a link says, and return what its last step shows."""
    bring_back(s, link)
    text = ""
    for step in link.steps:
        act = registry.ACTIONS[step["action"]]
        try:
            kwargs = registry.validate(act, step["arguments"])
            text = act.summary(s, **kwargs) if act.summary else ""
            act.run(s, **kwargs)
        except ActionError as error:
            raise ActionError(f"{act.name}: {error}") from error
    return text


@action(
    summary=lambda s, links: (
        f"Link to {len(links)} views" if len(links) > 1 else "Link to a view"
    )
)
def create_links(
    s: Session,
    links: Annotated[
        list[Annotated[list[ViewStep], Field(min_length=1, max_length=10)]],
        Field(
            min_length=1,
            max_length=20,
            description="For each link, what it does, one step after the other. Often "
            "one step is enough",
        ),
    ],
) -> list[NewLink]:
    """Make links for your answer in the chat. A click on one opens this view.

    Use them when several views belong to an answer, such as a map and a chart over
    time, or to offer another one. Make all of them in one call. This shows nothing yet.
    Then write each as a Markdown link with a name of your own, such as
    `[Map of the curtailment](#view-1)`. They work only in the chat of the app, and not
    in a report. What a step leaves out, such as the selection and the cases, will be as
    it is now, so for the whole network give `components` as an empty list. But the
    page keeps its drawing and the energy carriers that it draws, so say `drawing` if a
    link promises a map. A link shows the results that are there when it is clicked,
    also those of a later run.
    """
    found: list[NewLink] = []
    made: list[ViewLink] = []
    for number, steps in enumerate(links, 1):
        plan = as_now(s, steps)
        try:
            with back_after(s, always=True):
                shows = follow(s, plan)
        except ActionError as error:
            raise ActionError(f"Link {number}: {error}") from error
        made.append(replace(plan, shows=shows))
        link = f"{PREFIX}{len(s.links) + len(made)}"
        found.append({"link": link, "shows": shows})
    # Only once all of them work, so that none is left over.
    s.links = [*s.links, *made]
    return found


def find(s: Session, link: str) -> ViewLink:
    number = link.removeprefix(PREFIX)
    if not number.isdecimal() or not 0 < int(number) <= len(s.links):
        raise ActionError(f"There is no link '{link}'. Ask the agent for a new one.")
    return s.links[int(number) - 1]


@action(summary=lambda s, link: find(s, link).shows, shows_network=True)
def open_link(
    s: Session,
    link: Annotated[str, Field(description="From create_links, such as #view-1")],
) -> OpenedLink:
    """Open a link of create_links, as a click of the human on it does."""
    found = find(s, link)
    with back_after(s, always=False):
        follow(s, found)
    return {"shows": found.shows, "network": s.document.id}
