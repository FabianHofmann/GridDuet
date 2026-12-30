"""Links that the agent writes into its answers. Each one opens exactly one view."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal, TypedDict, get_args

from pydantic import BaseModel, ConfigDict, Field

from gridduet.core import registry
from gridduet.core.grid import ActionError, Json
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


def follow(s: Session, steps: list[tuple[str, Json]]) -> str:
    """Do the steps, and say what the last one shows."""
    text = ""
    for name, arguments in steps:
        act = registry.ACTIONS[name]
        try:
            kwargs = registry.validate(act, arguments)
            text = act.summary(s, **kwargs) if act.summary else ""
            act.run(s, **kwargs)
        except ActionError as error:
            raise ActionError(f"{name}: {error}") from error
    return text


def selects(step: ViewStep) -> bool:
    """Whether what was selected before makes no difference."""
    if step.action == "select":
        return step.arguments.get("mode", "replace") == "replace"
    has_own = step.arguments.get("components") is not None
    return has_own and step.action in {"show_overview", "show_statistics"}


def as_now(s: Session, steps: list[ViewStep]) -> list[tuple[str, Json]]:
    """What the views show now, for all that the steps leave out."""
    cases = s.compared_in({d.id: d.network for d in s.documents}).model_dump()
    shown = s.document.id
    cases["networks"] = [shown, *(i for i in cases["networks"] if i != shown)]
    before: list[tuple[str, Json]] = [("show_cases", cases)]
    first = next((step for step in steps if step.action != "show_cases"), None)
    if first is None or not selects(first):
        picked = {
            "components": s.chosen["selected_components"],
            "groups": s.chosen["selected_groups"],
        }
        before.append(("select", picked))
    return before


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
    """Make links for your answer in the chat. A click on one opens exactly this view.

    Use them when several views belong to an answer, such as a map and a chart over
    time, or to offer another one. Make all of them in one call. This shows nothing yet.
    Then write each as a Markdown link with a name of your own, such as
    `[Map of the curtailment](#view-1)`. They work only in the chat of the app, and not
    in a report. What a step leaves out, such as the selection and the cases, will be as
    it is now, so for the whole network give `components` as an empty list. A link
    shows the results that are there when it is clicked, also those of a later run.
    """
    found: list[NewLink] = []
    made: list[ViewLink] = []
    for number, steps in enumerate(links, 1):
        plan = as_now(s, steps)
        plan += [(step.action, step.arguments) for step in steps]
        try:
            with back_after(s, always=True):
                shows = follow(s, plan)
        except ActionError as error:
            raise ActionError(f"Link {number}: {error}") from error
        made.append(ViewLink(shows, plan))
        link = f"{PREFIX}{len(s.links) + len(made)}"
        found.append({"link": link, "shows": shows})
    # Only once all of them work, so that none is left over.
    s.links.extend(made)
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
        follow(s, found.steps)
    return {"shows": found.shows, "network": s.document.id}
