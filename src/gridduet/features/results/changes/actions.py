"""Tell the human and the agent what differs between two cases."""

from collections.abc import Sequence
from itertools import product
from typing import Annotated, cast

import pypsa
from pydantic import BaseModel, ConfigDict, Field

from gridduet.core import parts
from gridduet.core.document import Document
from gridduet.core.grid import ActionError
from gridduet.core.registry import action
from gridduet.core.session import Session, ViewRequest
from gridduet.features.results.changes import changes
from gridduet.features.results.painting import without_drawing

DIMENSIONS = ("network", "run", "scenario", "period")


class OneCase(BaseModel):
    """One run, scenario and period of a network, as far as it has them."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    network: Annotated[
        int | None,
        Field(description="Id from `networks` in get_state, by default the shown one"),
    ] = None
    run: Annotated[
        str | None,
        Field(
            description="Name of a solved run of its batch, by default the one "
            "that the views show"
        ),
    ] = None
    scenario: Annotated[
        str | None, Field(description="By default the one that the views show")
    ] = None
    period: Annotated[
        int | None, Field(description="By default the one that the views show")
    ] = None


Before = Annotated[
    OneCase | None,
    Field(description="By default the reference of what is compared, see show_cases"),
]
After = Annotated[
    OneCase | None,
    Field(description="By default the next one that is compared, or that there is"),
]


class ExplainedChanges(changes.Changes):
    before: OneCase
    after: OneCase
    choices: list[OneCase]
    """All that can be compared."""
    has_results: bool
    """Without results, only the inputs are compared."""
    outdated: bool


def source(document: Document, run: str | None) -> pypsa.Network:
    """The results, which have the inputs that they come from, or only the inputs."""
    return document.results_in(run) or document.network


def shown_run(s: Session, document: Document) -> str | None:
    """A run with the results of the network itself is one case with them."""
    return s.shown_run(document) or document.own_run


def runs_of(document: Document) -> list[str | None]:
    """The runs of the sensitivity, and the network itself if it is none of them."""
    runs: list[str | None] = [*document.runs]
    return [None, *runs] if document.is_apart or not runs else runs


def cases_of(document: Document) -> list[OneCase]:
    n = source(document, None)
    names: list[str | None] = [x["name"] for x in parts.scenarios(n)]
    years: list[int | None] = [x["year"] for x in parts.periods(n)]
    return [
        OneCase(network=document.id, run=run, scenario=scenario, period=period)
        for run, scenario, period in product(
            runs_of(document), names or [None], years or [None]
        )
    ]


def label(s: Session, case: OneCase) -> str:
    name = s.names().get(case.network or 0) if len(s.documents) > 1 else None
    keys = (name, case.run, case.scenario, case.period)
    return ", ".join(str(key) for key in keys if key is not None)


def complete(s: Session, case: OneCase) -> OneCase:
    """Fill in what the views show, and check that there is such a case."""
    document = s.document if case.network is None else s.require_network(case.network)
    run = shown_run(s, document) if case.run is None else case.run
    scenario, period = s.shown_in(source(document, run))
    found = OneCase(
        network=document.id,
        run=run,
        scenario=scenario if case.scenario is None else case.scenario,
        period=period if case.period is None else case.period,
    )
    choices = cases_of(document)
    if found not in choices:
        known = "; ".join(label(s, each) for each in choices)
        raise ActionError(f"There is no case '{label(s, found)}', only: {known}.")
    return found


def sources(s: Session) -> dict[int, pypsa.Network]:
    return {d.id: source(d, shown_run(s, d)) for d in s.documents}


def compared(s: Session) -> tuple[list[OneCase], str | None]:
    """What the statistics compare, and what differs in the first place."""
    chosen = s.compared_in(sources(s))
    found = []
    for id_ in chosen.networks:
        document = s.require_network(id_)
        shown = shown_run(s, document)
        scenario, period = s.shown_in(source(document, shown))
        runs: list[str | None] = [r for r in chosen.runs if r in document.runs]
        # A mean or a sum of others is no case of its own here.
        names: list[str | None] = [*chosen.scenarios] or [scenario]
        years: list[int | None] = [*chosen.periods] or [period]
        choices = cases_of(document)
        found += [
            case
            for case in (
                OneCase(
                    network=id_,
                    run=run,
                    scenario=name if scenario is not None else None,
                    period=year if period is not None else None,
                )
                for run, name, year in product(runs or [shown], names, years)
            )
            if case in choices
        ]
    several = (
        "network"
        if len(chosen.networks) > 1
        else "run"
        if len(chosen.runs) > 1
        else None
    )
    return list(dict.fromkeys(found)), chosen.difference or several


def differences(one: OneCase, other: OneCase) -> set[str]:
    """In what they differ. A network without scenarios or periods has none of these."""
    pairs = {key: (getattr(one, key), getattr(other, key)) for key in DIMENSIONS}
    return {
        key
        for key, (a, b) in pairs.items()
        if a != b and a is not None and b is not None
    }


def both_cases(
    s: Session, before: OneCase | None, after: OneCase | None
) -> tuple[OneCase, OneCase, list[OneCase]]:
    """Two cases, which differ in one way only if possible."""
    choices = [case for document in s.documents for case in cases_of(document)]
    if len(choices) < 2:
        raise ActionError(
            "There is only one case. Add a scenario or an investment period, or open "
            "another network to compare."
        )
    known, main = compared(s)
    is_comparing = len(known) > 1
    if main == "network":
        # The others are told from the reference on, so it goes first.
        reference = s.compared_in(sources(s)).reference
        known.sort(key=lambda case: case.network != reference)
    shown = complete(s, OneCase())

    def other(given: OneCase) -> OneCase:
        def distance(case: OneCase) -> tuple[int, bool]:
            found = differences(given, case)
            return len(found - {main}), main is not None and main not in found

        nearest = [*known, shown, *cases_of(s.document), *choices]
        if is_comparing:
            # Those that are compared go first, also if they differ in more.
            nearest = [case for case in known if case != given] or nearest
        return min((case for case in nearest if case != given), key=distance)

    if before is None and after is None:
        if is_comparing:
            has_main = [c for c in known if main and getattr(c, main) is not None]
            first = (has_main or known)[0]
            return first, other(first), choices
        # What is shown is compared with what comes before it.
        pair = sorted((shown, other(shown)), key=choices.index)
        return pair[0], pair[1], choices
    if before is None:
        second = complete(s, cast(OneCase, after))
        return other(second), second, choices
    first = complete(s, before)
    second = complete(s, after) if after else other(first)
    if first == second:
        raise ActionError("Both cases are the same. Choose two that differ.")
    return first, second, choices


def side_of(document: Document, case: OneCase) -> changes.Side:
    n = source(document, case.run)
    part = (
        document.inputs_of(case.scenario, case.period)
        if document.results_in(case.run) is None
        else document.results_of(n, case.scenario, case.period)
    )
    return changes.Side(part, case.period)


@action(tell=without_drawing)
def explain_changes(
    s: Session,
    before: Before = None,
    after: After = None,
    limit: Annotated[
        int, Field(ge=1, description="So many buses and so many branches at most")
    ] = 20,
) -> ExplainedChanges:
    """Say what changes from one network, run, scenario or period to another, and why.

    It goes from the inputs that differ to their effects: total cost and which
    technology it comes from, supply, capacities, prices and what sets them, and lines
    that are full more or less often. `elements` has the mean price of the buses and the
    mean use of the branches before and after, the largest changes first. No panel shows
    this, so tell the human what matters. show_changes shows it on the map, and
    edit_report adds it to the report, as a block of the kind `comparison`. Use this
    before you say what a scenario does. For the cause of one result, call
    explain_result.
    """
    first, second, choices = both_cases(s, before, after)
    documents = [s.require_network(case.network or 0) for case in (first, second)]
    without = unsolved(s, documents)
    found = changes.explain_changes(
        side_of(documents[0], first), side_of(documents[1], second), not without, limit
    )
    outdated = any(
        d.results_in(case.run) is not None and d.is_outdated(case.run)
        for d, case in zip(documents, (first, second), strict=True)
    )
    if without:
        found["note"] = f"{without} So this compares only the inputs."
    elif outdated:
        edits = (
            "The last edits do not count yet. Optimize again to see what they change."
        )
        found["note"] = f"{edits} {found['note']}".strip()
    return {
        **found,
        "before": first,
        "after": second,
        "choices": choices,
        "has_results": not without,
        "outdated": outdated,
    }


def unsolved(s: Session, documents: Sequence[Document]) -> str:
    """Says which of them have no results, or nothing."""
    ids = dict.fromkeys(d.id for d in documents if d.solved is None and not d.runs)
    if not ids:
        return ""
    if len(s.documents) == 1:
        return "There are no results yet."
    names = " and ".join(f"'{s.names()[i]}'" for i in ids)
    return f"{names} {'has' if len(ids) == 1 else 'have'} no results yet."


@action(
    summary=lambda s, draw=True, **_: (
        "Show what changes on the map" if draw else "Show the results on the map again"
    ),
    shows=lambda draw, before, after: (
        "compared results" if draw and not (before and after) else None
    ),
)
def show_changes(
    s: Session,
    before: Before = None,
    after: After = None,
    draw: Annotated[
        bool, Field(description="False brings back the colours of the results")
    ] = True,
) -> ViewRequest:
    """Colour the network by what changes between two cases, while you explain it.

    It opens the panel `overview`. The buses have the change of their mean price, and
    the branches that of their mean use. A legend names both cases, and the human can
    bring back the results there. Say the causes in the chat, see explain_changes.
    """
    if not draw:
        return s.show("show_changes", before=None, after=None, draw=False)
    if s.shown_solved(s.document) is None:
        raise ActionError("There are no results. Call optimize first.")
    first, second, _ = both_cases(s, before, after)
    documents = [s.require_network(case.network or 0) for case in (first, second)]
    if without := unsolved(s, documents):
        raise ActionError(f"{without} Optimize first.")
    given = {"before": first.model_dump(), "after": second.model_dump()}
    return s.show("show_changes", **given, draw=True)
