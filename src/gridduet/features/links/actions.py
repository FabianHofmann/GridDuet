"""Links that the agent writes into its answers. Each one opens exactly one view."""

from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from typing import Annotated, Any, Literal, TypedDict, get_args

from pydantic import BaseModel, ConfigDict, Field

from gridduet.core import registry, selection
from gridduet.core.grid import ActionError, Json
from gridduet.core.panels import CONTENT, DRAWN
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
    "show_report_block",
    "open_panel",
    "look_at",
    "select",
    "show_cases",
]
"""Actions that change nothing but what the human sees."""
CHOOSING = {"show_cases", "select"}
SELECTED_IN = CONTENT.keys() - {"components"}
"""Panels that show only what is selected."""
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


def run(s: Session, name: str, arguments: Json) -> str:
    """Do a step, and say what it shows."""
    act = registry.ACTIONS[name]
    try:
        kwargs = registry.validate(act, arguments)
        text = act.summary(s, **kwargs) if act.summary else ""
        act.run(s, **kwargs)
    except ActionError as error:
        raise ActionError(f"{name}: {error}") from error
    return text


def content_of(step: Json) -> registry.Content | None:
    act = registry.ACTIONS[step["action"]]
    return act.shows(**registry.validate(act, step["arguments"])) if act.shows else None


def cases_of(s: Session, step: Json) -> dict[str, set[Any]]:
    """What a step shows now, out of all networks, runs, scenarios and periods."""
    content = content_of(step)
    if content is None:
        return {}
    is_input = content.endswith("inputs")
    found = {d.id: d.network if is_input else s.shown_solved(d) for d in s.documents}
    networks = {id_: n for id_, n in found.items() if n is not None}
    shown = networks.get(s.document.id)
    if shown is None:
        # The step says that there are no results.
        return {}
    if content.startswith("compared"):
        cases = s.compared_in(networks)
        extra = {"mean"} if cases.expected else set()
        return {
            "network": set(cases.networks),
            "run": set() if is_input else set(cases.runs),
            "scenario": set(cases.scenarios) | extra,
            "period": set(cases.periods) | ({"sum"} if cases.total else set()),
        }
    scenario, period = s.shown_in(shown)
    one = {
        "run": None if is_input else s.shown_run(s.document),
        "scenario": scenario,
        "period": period,
    }
    return {kind: set() if x is None else {x} for kind, x in one.items()}


def selected_for(link: ViewLink) -> list[str]:
    """Which selections decide what the link shows."""
    needed = {"chosen"} if link.is_selection else set()
    for step in link.steps:
        name, arguments = step["action"], step["arguments"]
        if name in {"show_overview", "show_statistics"}:
            if arguments.get("components") is not None:
                break
            needed.add("chosen" if name == "show_overview" else "charted")
        elif name == "open_panel" and arguments["panel"] in SELECTED_IN:
            is_chart = arguments["panel"] not in DRAWN
            needed.add("charted" if is_chart else "chosen")
    if link.charted is None and "charted" in needed:
        needed = {"chosen"}
    return sorted(needed)


def make(s: Session, steps: list[ViewStep]) -> ViewLink:
    """A link that keeps what the views show now, for all that the steps leave out.

    This changes the views. What the first steps choose is kept in the same way.
    """
    first = [step.action in CHOOSING for step in steps]
    count = first.index(False) if False in first else len(steps)
    if any(first[count:]):
        raise ActionError("show_cases and select have to come before the other steps.")
    shows = ""
    for step in steps[:count]:
        shows = run(s, step.action, step.arguments)
    cases, one = s.cases, s.shown_run(s.document)
    if not cases.runs and one is not None:
        cases = cases.model_copy(update={"runs": [one]})
    rest = [step.model_dump() for step in steps[count:]]
    link = ViewLink(
        steps=rest,
        network=s.document.id,
        cases=cases,
        scenario=s.scenario,
        period=s.period,
        chosen=deepcopy(s.chosen),
        charted=deepcopy(s.charted),
        is_selection=any(step.action == "select" for step in steps[:count]),
        seen=[cases_of(s, step) for step in rest],
    )
    return replace(link, shows=follow(s, link) or shows)


def bring_back(s: Session, link: ViewLink) -> None:
    """Show the network, the cases and the selection of a link.

    What no longer exists is an error only if the link shows something of it.
    """
    before = s.scenario, s.period, [s.shown_run(d) for d in s.documents]
    s.document = s.require_network(link.network)
    known = {d.id for d in s.documents}
    networks = [id_ for id_ in link.cases.networks if id_ in known]
    s.cases = link.cases.model_copy(update={"networks": networks})
    s.scenario, s.period = link.scenario, link.period
    if (s.scenario, s.period, [s.shown_run(d) for d in s.documents]) != before:
        s.forget_shown_results()
    for step, seen in zip(link.steps, link.seen, strict=True):
        now = cases_of(s, step)
        for kind, names in seen.items():
            if now and names - now[kind]:
                raise ActionError(f"A {kind} that it shows is not there any more.")
    s.chosen = selection.follow(s.network, link.chosen)
    s.charted = link.charted and selection.follow(s.network, link.charted)
    for name in selected_for(link):
        old, new = getattr(link, name), getattr(s, name)
        if any(old[key] != new[key] for key in PICKED):
            raise ActionError("Something that it shows is not in the network any more.")


def follow(s: Session, link: ViewLink) -> str:
    """Do what a link says, and return what its last step shows."""
    bring_back(s, link)
    text = ""
    for step in link.steps:
        text = run(s, step["action"], step["arguments"])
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
            "one step is enough. show_cases and select come first",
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
        try:
            with back_after(s, always=True):
                one = make(s, steps)
        except ActionError as error:
            raise ActionError(f"Link {number}: {error}") from error
        made.append(one)
        link = f"{PREFIX}{len(s.links) + len(made)}"
        found.append({"link": link, "shows": one.shows})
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
