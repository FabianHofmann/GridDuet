"""Tell the human and the agent what differs between two cases."""

from collections.abc import Sequence
from itertools import product
from typing import Annotated, Literal, cast

import pypsa
from pydantic import BaseModel, ConfigDict, Field

from gridduet.core import parts
from gridduet.core.document import Document
from gridduet.core.grid import ActionError
from gridduet.core.registry import action
from gridduet.core.session import Session, ViewRequest
from gridduet.features.results.changes import changes

DIMENSIONS = ("network", "scenario", "period")


class OneCase(BaseModel):
    """One scenario and one period of a network, as far as it has them."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    network: Annotated[
        int | None,
        Field(description="Id from `networks` in get_state, by default the shown one"),
    ] = None
    scenario: Annotated[
        str | None, Field(description="By default the one that the views show")
    ] = None
    period: Annotated[
        int | None, Field(description="By default the one that the views show")
    ] = None


By = Annotated[
    Literal["network", "period"] | None,
    Field(
        description="What differs between both. `network` compares two open networks "
        "and `period` two investment periods of the shown one, in the scenario that "
        "the views show. Not needed with `before` and `after`"
    ),
]
Before = Annotated[
    OneCase | None,
    Field(
        description="By default the first of those that are compared, see show_cases"
    ),
]
After = Annotated[
    OneCase | None,
    Field(description="By default the next one that is compared, or that there is"),
]


class ExplainedChanges(changes.Changes):
    before: OneCase
    after: OneCase
    choices: list[OneCase]
    """All that can be compared, or with `by` those that differ in that."""
    has_results: bool
    """Without results, only the inputs are compared."""
    outdated: bool


def source(document: Document) -> pypsa.Network:
    """The results, which have the inputs that they come from, or only the inputs."""
    return document.network if document.solved is None else document.solved


def cases_of(document: Document) -> list[OneCase]:
    n = source(document)
    names: list[str | None] = [x["name"] for x in parts.scenarios(n)]
    years: list[int | None] = [x["year"] for x in parts.periods(n)]
    return [
        OneCase(network=document.id, scenario=scenario, period=period)
        for scenario, period in product(names or [None], years or [None])
    ]


def label(s: Session, case: OneCase) -> str:
    name = s.names().get(case.network or 0) if len(s.documents) > 1 else None
    keys = (name, case.scenario, case.period)
    return ", ".join(str(key) for key in keys if key is not None)


def complete(s: Session, case: OneCase) -> OneCase:
    """Fill in what the views show, and check that there is such a case."""
    document = s.document if case.network is None else s.require_network(case.network)
    scenario, period = s.shown_in(source(document))
    found = OneCase(
        network=document.id,
        scenario=scenario if case.scenario is None else case.scenario,
        period=period if case.period is None else case.period,
    )
    choices = cases_of(document)
    if found not in choices:
        known = "; ".join(label(s, each) for each in choices)
        raise ActionError(f"There is no case '{label(s, found)}', only: {known}.")
    return found


def compared(s: Session) -> tuple[list[OneCase], str | None]:
    """What the statistics compare, and what differs in the first place."""
    chosen = s.compared_in({d.id: source(d) for d in s.documents})
    found = []
    for id_ in chosen.networks:
        document = s.require_network(id_)
        scenario, period = s.shown_in(source(document))
        # A mean or a sum of others is no case of its own here.
        names: list[str | None] = [*chosen.scenarios] or [scenario]
        years: list[int | None] = [*chosen.periods] or [period]
        choices = cases_of(document)
        found += [
            case
            for case in (
                OneCase(
                    network=id_,
                    scenario=name if scenario is not None else None,
                    period=year if period is not None else None,
                )
                for name, year in product(names, years)
            )
            if case in choices
        ]
    several = "network" if len(chosen.networks) > 1 else None
    return list(dict.fromkeys(found)), chosen.difference or several


def differences(one: OneCase, other: OneCase) -> set[str]:
    """In what they differ. A network without scenarios or periods has none of these."""
    pairs = {key: (getattr(one, key), getattr(other, key)) for key in DIMENSIONS}
    return {
        key
        for key, (a, b) in pairs.items()
        if a != b and a is not None and b is not None
    }


def cases_along(s: Session, by: Literal["network", "period"]) -> list[OneCase]:
    """The open networks, or the periods of the shown one, and else what is shown."""
    if by == "network":
        found = [complete(s, OneCase(network=d.id)) for d in s.documents]
        problem = "Only one network is open. Open or duplicate one to compare."
    else:
        shown = complete(s, OneCase())
        found = [c for c in cases_of(s.document) if c.scenario == shown.scenario]
        problem = "The network has only one investment period."
    if len(found) < 2:
        raise ActionError(problem)
    return found


def pair_along(
    s: Session,
    by: Literal["network", "period"],
    before: OneCase | None,
    after: OneCase | None,
) -> tuple[OneCase, OneCase, list[OneCase]]:
    """Two networks or periods. Without a choice, those that the statistics compare."""
    choices = cases_along(s, by)

    def beside(one: OneCase, steps: tuple[int, int]) -> OneCase:
        """What comes next to a case, on the first of both sides that has one."""
        keys = [getattr(case, by) for case in choices]
        at = keys.index(getattr(one, by))
        return next(choices[at + i] for i in steps if 0 <= at + i < len(choices))

    first = complete(s, before) if before else None
    second = complete(s, after) if after else None
    if first is None and second is None:
        chosen = s.compared_in({d.id: source(d) for d in s.documents})
        keys = chosen.networks if by == "network" else chosen.periods
        known = {getattr(case, by): case for case in choices}
        compared = [known[key] for key in keys if key in known]
        if len(compared) > 1:
            return compared[0], compared[1], choices
        # What is shown is compared with what comes before it.
        shown = complete(s, OneCase())
        pair = sorted((shown, beside(shown, (-1, 1))), key=choices.index)
        return pair[0], pair[1], choices
    if by == "period":
        for case in (first, second):
            if case is not None and case.network != s.document.id:
                raise ActionError(
                    "`by` period is about the shown network. Show the other one first, "
                    "with show_cases."
                )
    first = first or beside(cast(OneCase, second), (-1, 1))
    second = second or beside(first, (1, -1))
    if getattr(first, by) == getattr(second, by):
        raise ActionError(f"Both cases have the same {by}. Choose two that differ.")
    return first, second, choices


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
    n = source(document)
    part = (
        document.inputs_of(case.scenario, case.period)
        if document.solved is None
        else document.results_of(n, case.scenario, case.period)
    )
    return changes.Side(part, case.period)


@action()
def explain_changes(
    s: Session,
    before: Before = None,
    after: After = None,
    by: By = None,
    limit: Annotated[
        int, Field(ge=1, description="So many buses and so many branches at most")
    ] = 20,
) -> ExplainedChanges:
    """Say what changes from one network, scenario or period to another, and why.

    It goes from the inputs that differ to their effects: total cost and which
    technology it comes from, supply, capacities, prices and what sets them, and lines
    that are full more or less often. `elements` has the mean price of the buses and the
    mean use of the branches before and after, the largest changes first. The human sees
    the same for two networks in the panel `compare` and for two periods in `pathway`,
    see show_changes. Two scenarios have no panel, so tell the human yourself what
    differs. Use this before you say what a scenario does. For the cause of one result,
    call explain_result.
    """
    first, second, choices = (
        pair_along(s, by, before, after) if by else both_cases(s, before, after)
    )
    documents = [s.require_network(case.network or 0) for case in (first, second)]
    without = unsolved(s, documents)
    found = changes.explain_changes(
        side_of(documents[0], first), side_of(documents[1], second), not without, limit
    )
    outdated = any(d.solved is not None and d.results_outdated for d in documents)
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
    ids = dict.fromkeys(d.id for d in documents if d.solved is None)
    if not ids:
        return ""
    if len(s.documents) == 1:
        return "There are no results yet."
    names = " and ".join(f"'{s.names()[i]}'" for i in ids)
    return f"{names} {'has' if len(ids) == 1 else 'have'} no results yet."


@action(
    summary=lambda s, draw=True, **_: (
        "Show what changes on the map" if draw else "Show the results on the map again"
    )
)
def show_changes(
    s: Session,
    before: Before = None,
    after: After = None,
    by: By = None,
    draw: Annotated[
        bool,
        Field(
            description="Colour the buses by the change of their price, "
            "and the branches by the change of their use. False brings back the "
            "colours of the results"
        ),
    ] = True,
) -> ViewRequest:
    """Choose which two cases the human compares, and colour the network by the change.

    It opens the panel `compare` for two networks, and `pathway` for two investment
    periods of the shown one, with the map or the schematic above the explanation. All
    other panels keep the colours of the results. For scenarios, use show_statistics
    with `group_by` scenario.
    """
    if not (draw or before or after or by):
        return s.show("show_changes", before=None, after=None, by=None, draw=False)
    if draw and s.solved is None:
        raise ActionError("There are no results. Call optimize first.")
    if by is None and before is None and after is None:
        by = "network" if len(s.documents) > 1 else "period"
    if by is None:
        first, second, _ = both_cases(s, before, after)
        by = "period" if first.network == second.network else "network"
        if first.network == second.network and first.period == second.period:
            raise ActionError(
                "Both cases are scenarios of one network, which have no panel. Compare "
                "them with show_statistics and `group_by` scenario, or explain_changes."
            )
        before, after = first, second
    first, second, _ = pair_along(s, by, before, after)
    documents = [s.require_network(case.network or 0) for case in (first, second)]
    if draw and (without := unsolved(s, documents)):
        raise ActionError(f"{without} Optimize first.")
    given = {"before": first.model_dump(), "after": second.model_dump()}
    return s.show("show_changes", **given, by=by, draw=draw)
