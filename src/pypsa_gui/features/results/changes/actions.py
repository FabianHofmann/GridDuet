"""Tell the human and the agent what differs between two cases."""

from itertools import product
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from pypsa_gui.core import parts
from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.registry import action
from pypsa_gui.core.session import Session, ViewRequest
from pypsa_gui.features.results.changes import changes


class OneCase(BaseModel):
    """One scenario and one period, as far as the network has them."""

    model_config = ConfigDict(extra="forbid")
    scenario: Annotated[
        str | None, Field(description="By default the one that the views show")
    ] = None
    period: Annotated[
        int | None, Field(description="By default the one that the views show")
    ] = None

    @property
    def label(self) -> str:
        names = [str(key) for key in (self.scenario, self.period) if key is not None]
        return ", ".join(names)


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


def both_cases(
    s: Session, before: OneCase | None, after: OneCase | None
) -> tuple[OneCase, OneCase, list[OneCase]]:
    n = s.network if s.solved is None else s.solved
    names: list[str | None] = [x["name"] for x in parts.scenarios(n)]
    years: list[int | None] = [x["year"] for x in parts.periods(n)]
    pairs = [
        OneCase(scenario=scenario, period=period)
        for scenario, period in product(names or [None], years or [None])
    ]
    if len(pairs) < 2:
        raise ActionError(
            "There is only one case. Add a scenario or an investment period to compare."
        )
    chosen = s.compared_in({s.document.id: n})
    names, years = [*chosen.scenarios] or [None], [*chosen.periods] or [None]
    compared = [
        OneCase(scenario=scenario, period=period)
        for scenario, period in product(names, years)
    ]
    scenario, period = s.shown_in(n)

    def complete(case: OneCase) -> OneCase:
        found = OneCase(
            scenario=scenario if case.scenario is None else case.scenario,
            period=period if case.period is None else case.period,
        )
        if found not in pairs:
            known = "; ".join(pair.label for pair in pairs)
            raise ActionError(f"There is no case '{found.label}', only: {known}.")
        return found

    # With nothing to compare, what the views show is compared with the first case.
    # A mean or a sum of others is no case of its own here.
    known = [case for case in compared if case in pairs]
    if len(known) < 2:
        known = [pairs[0], complete(OneCase())]
    known += [case for case in pairs if case not in known]
    second = complete(after) if after else None
    first = (
        complete(before) if before else next(case for case in known if case != second)
    )
    second = second or next(case for case in known if case != first)
    if first == second:
        raise ActionError("Both cases are the same. Choose two that differ.")
    return first, second, pairs


@action()
def explain_changes(
    s: Session,
    before: Before = None,
    after: After = None,
    limit: Annotated[
        int, Field(ge=1, description="So many buses and so many branches at most")
    ] = 20,
) -> ExplainedChanges:
    """Say what changes from one scenario or period to another, and why.

    It goes from the inputs that differ to their effects: total cost and which
    technology it comes from, supply, capacities, prices and what sets them, and lines
    that are full more or less often. `elements` has the mean price of the buses and the
    mean use of the branches before and after, the largest changes first. The human sees
    the same in the panel `changes`, and on the map with show_changes. Use this before
    you say what a scenario does. For the cause of one result, call explain_result.
    """
    first, second, choices = both_cases(s, before, after)
    solved = s.solved
    networks = [
        s.document.inputs_of(case.scenario, case.period)
        if solved is None
        else s.document.results_of(solved, case.scenario, case.period)
        for case in (first, second)
    ]
    found = changes.explain_changes(
        changes.Side(networks[0], first.period),
        changes.Side(networks[1], second.period),
        s.inputs,
        solved is not None,
        limit,
    )
    return {
        **found,
        "before": first,
        "after": second,
        "choices": choices,
        "has_results": solved is not None,
        "outdated": solved is not None and s.results_outdated,
    }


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
    if draw or before or after:
        if draw and s.solved is None:
            raise ActionError("There are no results. Call optimize first.")
        first, second, _ = both_cases(s, before, after)
        given = {"before": first.model_dump(), "after": second.model_dump()}
        return s.show("show_changes", **given, draw=draw)
    return s.show("show_changes", before=None, after=None, draw=False)
