"""Tell the human and the agent what differs between two cases."""

from collections.abc import Sequence
from itertools import product
from typing import Annotated, Any

import pypsa
from pydantic import BaseModel, ConfigDict, Field

from pypsa_gui.core import parts
from pypsa_gui.core.document import Document
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session, ViewRequest
from pypsa_gui.features.results.changes import changes


class OneCase(BaseModel):
    """One scenario and one period of a network, as far as it has them."""

    model_config = ConfigDict(extra="forbid")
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
    """All that can be compared."""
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


def compared(s: Session) -> list[OneCase]:
    """What the statistics compare. The first two differ in the main dimension."""
    chosen = s.compared_in({d.id: source(d) for d in s.documents})
    found = [
        case
        for id_ in chosen.networks
        # A mean or a sum of others is no case of its own here.
        for case in cases_of(s.require_network(id_))
        if case.scenario is None or case.scenario in chosen.scenarios
        if case.period is None or case.period in chosen.periods
    ]
    several = "network" if len(chosen.networks) > 1 else "period"
    main = chosen.difference or several
    order: dict[str, list[Any]] = {
        "network": chosen.networks,
        "scenario": chosen.scenarios,
        "period": chosen.periods,
    }

    def place(case: OneCase) -> list[int]:
        """The others come first, so the main one changes from each case to the next."""
        keys = [key for key in order if key != main] + [main]
        values = [getattr(case, key) for key in keys]
        return [
            order[key].index(value) if value in order[key] else 0
            for key, value in zip(keys, values, strict=True)
        ]

    return sorted(found, key=place)


def both_cases(
    s: Session, before: OneCase | None, after: OneCase | None
) -> tuple[OneCase, OneCase, list[OneCase]]:
    choices = [case for document in s.documents for case in cases_of(document)]
    if len(choices) < 2:
        raise ActionError(
            "There is only one case. Add a scenario or an investment period, or open "
            "another network to compare."
        )
    known = compared(s)
    if len(known) < 2:
        # What the views show is compared with the first case, if possible of the same
        # network.
        own = cases_of(s.document)
        own = own if len(own) > 1 else choices
        known = [own[0], complete(s, OneCase()), *own]
    known += choices
    second = complete(s, after) if after else None
    first = (
        complete(s, before)
        if before
        else next(case for case in known if case != second)
    )
    second = second or next(case for case in known if case != first)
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
    return changes.Side(part, case.period, n)


@action()
def explain_changes(
    s: Session,
    before: Before = None,
    after: After = None,
    limit: Annotated[
        int, Field(ge=1, description="So many buses and so many branches at most")
    ] = 20,
) -> ExplainedChanges:
    """Say what changes from one network, scenario or period to another, and why.

    It goes from the inputs that differ to their effects: total cost and which
    technology it comes from, supply, capacities, prices and what sets them, and lines
    that are full more or less often. `elements` has the mean price of the buses and the
    mean use of the branches before and after, the largest changes first. The human sees
    the same in the panel `changes`, and on the map with show_changes. Use this before
    you say what a scenario does. For the cause of one result, call explain_result.
    """
    first, second, choices = both_cases(s, before, after)
    documents = [s.require_network(case.network or 0) for case in (first, second)]
    without = unsolved(s, documents)
    found = changes.explain_changes(
        side_of(documents[0], first), side_of(documents[1], second), not without, limit
    )
    if without:
        found["note"] = f"{without} So this compares only the inputs."
    return {
        **found,
        "before": first,
        "after": second,
        "choices": choices,
        "has_results": not without,
        "outdated": any(d.solved is not None and d.results_outdated for d in documents),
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

    It opens the overview with the map or the schematic. To open the panel with the
    explanation as well, which covers the chat, call open_panel with `changes`.
    """
    if not (draw or before or after):
        return s.show("show_changes", before=None, after=None, draw=False)
    if draw and s.solved is None:
        raise ActionError("There are no results. Call optimize first.")
    first, second, _ = both_cases(s, before, after)
    documents = [s.require_network(case.network or 0) for case in (first, second)]
    if draw and (without := unsolved(s, documents)):
        raise ActionError(f"{without} Optimize first.")
    given = {"before": first.model_dump(), "after": second.model_dump()}
    return s.show("show_changes", **given, draw=draw)
