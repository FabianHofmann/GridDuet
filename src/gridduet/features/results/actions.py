"""Read the results of the last run, and sum up the inputs."""

from collections.abc import Iterable
from dataclasses import replace
from typing import Annotated, Any, Literal, cast

import pandas as pd
import pypsa
from pydantic import Field

from gridduet.core import grid, groups, parts, selection
from gridduet.core import workflow as flows
from gridduet.core.catalogue import CATALOGUE, ComponentType
from gridduet.core.document import Document
from gridduet.core.grid import ActionError
from gridduet.core.panels import Drawing
from gridduet.core.parts import Cases, Dimension
from gridduet.core.refs import GroupRef, Shown, label
from gridduet.core.registry import Content, action, later
from gridduet.core.selection import Selected, Selection
from gridduet.core.session import Session, ViewRequest, require_cases
from gridduet.core.sweep import Sweep
from gridduet.features.results import (
    analysis,
    choices,
    metrics,
    over_time,
    statistics,
    years,
)
from gridduet.features.results import flows as energy
from gridduet.features.results.analysis import Analysis
from gridduet.features.results.cases import (
    DIMENSIONS,
    Compared,
    Comparison,
    Read,
    compare,
    members_of,
    runs_of,
)
from gridduet.features.results.choices import AnalysisChoices
from gridduet.features.results.explain.explain import Explained, explain_kept
from gridduet.features.results.facts import Rows, covered, facts
from gridduet.features.results.flows import EnergyFlows
from gridduet.features.results.inputs import input_facts
from gridduet.features.results.lent import lend
from gridduet.features.results.map_lines import LineValue
from gridduet.features.results.metrics import LIMIT_PRICE, METRICS, Metric, Source
from gridduet.features.results.over_time import AnalysisOverTime, DayPattern
from gridduet.features.results.painting import MOST_PARTS, without_drawing
from gridduet.features.results.picking import EXCEPT
from gridduet.features.results.relative import Per
from gridduet.features.results.sensitivity import Sensitivity, sensitivity
from gridduet.features.results.stages import KnownWorkflow, results_of
from gridduet.features.results.statistics import (
    Dispatch,
    PreviousNumbers,
    SnapshotState,
    Statistics,
)
from gridduet.features.results.summary import InputSummary, summary
from gridduet.features.results.tables import (
    Head,
    ResultSeries,
    ResultTables,
    result_series,
    result_tables,
)

Step = Annotated[
    str | None,
    Field(
        description="A run of the sensitivity or workflow, or a step of the last "
        "optimization. By "
        "default what the views show"
    ),
]


WHERE = (
    'Keep only these groups, for example {"carrier": ["wind", "solar"]}, or leave '
    'some out with "not " before the name, as in {"not carrier": ["solar"]}'
)
RelativeTo = Annotated[
    Per | None,
    Field(
        description="No plain values: `total` for shares in % of the sum of the chart; "
        "`reference` for changes in % of that sum in the reference, which needs a "
        "`difference` in the cases; `demand` for costs per MWh, energy in % or storage "
        "in days of the demand of the network, or of the `bus_carrier` in `where`. "
        "Only for sums, and not over time"
    ),
]
Most = Annotated[
    Annotated[int, Field(ge=1, le=30)] | None,
    Field(
        description="Sum up as Other all but the largest groups, or parts if it is "
        "split or a map. By default 25 groups and 8 parts",
    ),
]
Lines = Annotated[
    LineValue | None,
    Field(
        description="Only for a map: also draw the net `flow` or the `capacity` "
        "between the places, as wide as their value. Best with one energy carrier"
    ),
]
LinesBy = Annotated[
    str | None,
    Field(
        description="With `lines`: one line and colour for each of these, such as "
        "carrier, new_or_existing or a group of your own. By default bus_carrier"
    ),
]
Second = Annotated[
    Metric | None,
    Field(
        description="Only for a map: a second statistic in a half circle below that "
        "of `metric`, with a scale of its own, such as storage_capacity below "
        "capacity. Only for sums without two sides, such as supply and withdrawal, and "
        "without `per`"
    ),
]


def of_step(document: Document, step: str) -> pypsa.Network | None:
    """The results of a run of the sensitivity, or of a step of the last run."""
    return document.runs.get(step) or document.step_results.get(step)


def solved_in_all(s: Session, step: str | None) -> tuple[pypsa.Network, Head]:
    """The results with all scenarios and periods."""
    shown = s.shown_run(s.document)
    results = s.shown_solved(s.document) if step is None else of_step(s.document, step)
    run = step if step in s.document.runs else None if step else shown
    if results is None and step is not None:
        raise ActionError(f"There are no results of a step '{step}'.")
    if results is None:
        raise ActionError("There are no results. Call optimize first.")
    head: Head = {
        "outdated": s.document.is_outdated(run),
        "objective": grid.to_json(results.objective),
    }
    return results, head


def solved(s: Session, step: str | None) -> tuple[pypsa.Network, Head]:
    results, head = solved_in_all(s, step)
    return s.shown_results(results), head


def networks_of(
    s: Session, source: Source, step: str | None
) -> dict[int, pypsa.Network]:
    """What there is to compare: all open networks, or those with results."""
    if source == "inputs":
        return {d.id: d.network for d in s.documents}
    found = {
        d.id: s.shown_solved(d) if step is None else of_step(d, step)
        for d in s.documents
    }
    return {id_: n for id_, n in found.items() if n is not None}


def compared(
    s: Session,
    source: Source,
    step: str | None,
    cases: Cases | None = None,
    in_groups: list[GroupRef] | None = None,
    *,
    by: Iterable[str | None] = (),
    single: bool = False,
    money: bool = False,
    over_years: bool = False,
) -> tuple[Comparison, Head]:
    """What the charts sum up, for each case. The inputs are there before any run.

    `by` is what the chart is grouped by. Grouped by networks, scenarios or periods, it
    compares all of them if no others were chosen. `single` is for what shows one case,
    and `money` for what has a currency. `over_years` compares all that has a year, see
    `years.py`.
    """
    if source == "inputs" and step is not None:
        raise ActionError("Inputs have no `step`.")
    networks = networks_of(s, source, step)
    is_asked = cases is not None
    if over_years:
        pathways = s.pathways()
        # One that has no results is said to be missing.
        known_years = {d.id: networks.get(d.id, d.network) for d in s.documents}
        if cases is None:
            # A single one is only what the views show, unless it has several years.
            is_chosen = max(len(s.cases.networks), len(s.cases.periods)) > 1
            several = s.cases.networks if is_chosen else []
            cases = s.cases.model_copy(update={"networks": several})
        has_chosen_periods = len(cases.periods) > 1
        cases = years.over_years(known_years, pathways, cases)
    chosen = (cases or s.cases).networks or [s.document.id]
    if "network" in by and len(chosen) < 2:
        everything = [document.id for document in s.documents]
        chosen = list(dict.fromkeys([*chosen, *everything]))
        cases = (cases or s.cases).model_copy(update={"networks": chosen})
    documents = [s.require_network(id_) for id_ in chosen]
    if not any(id_ in networks for id_ in chosen):
        # Says what is missing.
        solved_in_all(s, step)
        raise ActionError("These networks have no results. Optimize them first.")
    names = s.names()
    notes = [
        f"'{names[d.id]}' has no results yet" for d in documents if d.id not in networks
    ]
    if cases is not None and is_asked:
        # The views may show what is gone. What someone asks for must be there.
        require_cases([networks[id_] for id_ in chosen if id_ in networks], cases)
    wanted = s.compared_in(networks, cases)
    used = [s.require_network(id_) for id_ in wanted.networks]
    if over_years:
        left = years.require_years(used, networks, pathways, wanted)
        notes += [f"'{names[d.id]}' has no year" for d in used if d not in left]
        used = left
    difference = (cases or s.cases).difference
    asked = (cases or s.cases).reference
    is_missing = asked in chosen and asked not in networks
    if asked is not None and asked not in chosen and difference == "network" and cases:
        raise ActionError(
            f"The reference '{names.get(asked, str(asked))}' must be one of `networks`."
        )
    if difference == "network" and is_missing and wanted.reference is not None:
        notes.append(f"'{names[wanted.reference]}' is the reference instead")
    count = parts.count(wanted)
    if source == "inputs" or step is not None:
        # The inputs are those of the network, and a step is one run.
        wanted.runs = []
    elif "run" in by and count["run"] < 2:
        known_runs = list(dict.fromkeys(name for d in used for name in d.runs))
        first_run = wanted.runs if difference == "run" else []
        wanted.runs = list(dict.fromkeys([*first_run, *known_runs]))
    if "scenario" in by and count["scenario"] == 1:
        known = [each["name"] for d in used for each in parts.scenarios(networks[d.id])]
        # The reference is the first one.
        shown = s.shown_in(networks[used[0].id])[0] or known[0]
        first = [*wanted.scenarios, shown][:1] if difference == "scenario" else []
        wanted.scenarios = list(dict.fromkeys([*first, *known]))
    if "period" in by and count["period"] == 1:
        all_years = sorted(
            each["year"] for d in used for each in parts.periods(networks[d.id])
        )
        year = s.shown_in(networks[used[0].id])[1] or all_years[0]
        start = [*wanted.periods, year][:1] if difference == "period" else []
        wanted.periods = list(dict.fromkeys([*start, *all_years]))
    if difference is not None:
        is_there = parts.count(wanted)[difference] > 1
        wanted.difference = difference if is_there else None
    if single:
        wanted, used = parts.first(wanted), used[:1]

    # Outside of it, a group can be missing.
    home = s.document.id
    is_alone = all(document.id == home for document in used)
    lender = None if is_alone else input_facts(s.inputs, s.state_id)

    def grouped(document: Document, known: Rows) -> Rows:
        if lender is None or document.id == home:
            return known
        return lend(lender, known, document.network)

    def reader(document: Document) -> Read:
        shown = networks[document.id]

        def read(
            run: str, scenario: str | None, period: int | None
        ) -> tuple[Rows, pypsa.Network]:
            if source == "results":
                n = shown if step is not None else document.results_in(run or None)
                part = document.results_of(n or shown, scenario, period)
                return grouped(document, facts(part)), part
            part = document.inputs_of(scenario, period)
            return grouped(document, input_facts(part, document.state_id)), part

        return read

    def as_compared(document: Document) -> Compared:
        run = s.shown_run(document) if source == "results" and step is None else None
        has_runs = source == "results" and step is None
        return Compared(
            str(document.id),
            names[document.id],
            networks[document.id],
            reader(document),
            tuple(document.runs) if has_runs else (),
            run or "",
        )

    head: Head = {"outdated": False, "objective": None}
    if source == "results":
        head = {
            "outdated": any(
                d.is_outdated(run or None)
                for d in used
                for run in runs_of(as_compared(d), wanted)
            ),
            "objective": grid.to_json(networks[used[0].id].objective),
        }

    currencies = {names[d.id]: d.notes.get("currency") for d in used}
    is_common = len({*currencies.values()}) == 1
    head["currency"] = next(iter(currencies.values())) if is_common else None
    if not is_common and money:
        listed = ", ".join(f"{k}: {v or 'not set'}" for k, v in currencies.items())
        notes.append(f"The networks are in different currencies ({listed})")
    found = [as_compared(d) for d in used]
    if is_alone:
        # The selection has all of their members already.
        in_groups = None
    own = members_of(s.inputs, in_groups or ())
    if s.results is not None:
        own |= members_of(s.results, in_groups or ())
    comparison = replace(
        compare(
            wanted,
            found,
            in_groups or (),
            notes,
            tells_periods=not over_years or has_chosen_periods,
        ),
        home=str(home),
        own_members=frozenset(own),
    )
    return comparison, head


def dimensions(s: Session, source: Source, step: str | None) -> dict[Dimension, str]:
    """What the shown networks can be compared by, and what to call it."""
    networks = networks_of(s, source, step)
    chosen = s.compared_in(networks).networks
    batches = [d.batch for d in map(s.require_network, chosen) if d.batch and d.runs]
    has: dict[Dimension, bool] = {
        "network": len(networks) > 1,
        "run": source == "results" and step is None and bool(batches),
        "scenario": any(networks[id_].has_scenarios for id_ in chosen),
        "period": any(networks[id_].has_periods for id_ in chosen),
    }
    found = {key: DIMENSIONS[key] for key, is_there in has.items() if is_there}
    if "run" in found:
        found["run"] = batches[0].title
    return found


MetricOverTime = Annotated[
    Metric,
    Field(
        json_schema_extra={
            "enum": [key for key, each in METRICS.items() if each.over_time]
        }
    ),
]


@action(tell=without_drawing)
def get_results(
    s: Session,
    type: ComponentType | None = None,
    name: str | None = None,
    limit: Annotated[int, Field(ge=1)] = 50,
    step: Step = None,
) -> ResultTables | ResultSeries:
    """Get the results of the last optimization.

    Without arguments: objective and one table per component type, at most `limit`
    rows each. With `type` and `name`: the time series of that component.
    `outdated` is true if the network changed since.
    """
    if (type is None) != (name is None):
        raise ActionError("Give both `type` and `name`, or neither.")
    results, head = solved(s, step)
    if type is not None and name is not None:
        return cast(ResultSeries, head | result_series(results, type, name))
    found = {
        "tables": result_tables(results, limit),
        "exchanges": statistics.exchanges(results, limit),
    }
    return cast(ResultTables, head | found)


Chosen = Annotated[
    list[Shown] | None,
    Field(
        description="Only these components. A bus stands for everything at it, and a "
        "carrier for all that has it. With the type `Composite`, a composite is one "
        "element, and only what it exchanges with the network counts, at a bus inside "
        "of it only if something else is connected there, and then for each part"
    ),
]


def require_known(
    s: Session, results: pypsa.Network, components: list[Shown] | None
) -> None:
    """A component can be newer than the results, or gone since, but not neither."""
    for c in components or []:
        if c.type == "Composite":
            if c.name not in groups.instances(results):
                groups.require_composite(s.network, c.name)
        elif c.name not in grid.names(results, c.type):
            grid.require(s.network, c.type, c.name)


def require_all(s: Session, components: list[Shown] | None) -> None:
    for c in components or []:
        if c.type == "Composite":
            groups.require_composite(s.network, c.name)
        else:
            grid.require(s.network, c.type, c.name)


def as_shown(s: Session, chosen: Selection) -> list[Shown]:
    """A selection in the way that the views show its results."""
    composites, others = selection.loose(s.network, chosen)
    found = [Shown(type=groups.COMPOSITE_TYPE, name=name) for name in composites]
    return [*found, *(Shown(**ref) for ref in others)]


def select_shown(s: Session, components: list[Shown]) -> None:
    """Select these components, and all parts of the composites among them."""
    s.choose(
        [(c.type, c.name) for c in components if c.type != groups.COMPOSITE_TYPE],
        [
            (groups.COMPOSITE, c.name)
            for c in components
            if c.type == groups.COMPOSITE_TYPE
        ],
    )


@action(tell=without_drawing)
def get_statistics(
    s: Session,
    components: Chosen = None,
    step: Step = None,
    source: Annotated[
        Source, Field(description="`inputs` needs no optimization")
    ] = "results",
) -> Statistics | InputSummary:
    """Sum up the network by technology: start here to describe it or explain a result.

    For the last optimization, it gives capacities, energy, curtailment, costs and
    market values of each carrier, and the mean price for each kind of bus. `total_cost`
    includes the capital cost of existing capacity, which the objective leaves out.

    With the source `inputs`, it gives the numbers below the drawing in the Overview of
    Prepare: how many components there are of each type, installed capacity, storage and
    demand, and capacities and costs by technology. Components that are not active or
    not built in the shown period count there, but have no capacity. A composite counts
    with all of its parts. `demand` is what loads take, as in the results, while the
    metric `demand` of get_analysis subtracts what loads give, such as emissions.
    """
    if source == "inputs":
        if step is not None:
            raise ActionError("Inputs have no `step`.")
        require_all(s, components)
        known = input_facts(s.period_inputs, s.state_id)
        return cast(InputSummary, summary(known, s.inputs, components))
    results, head = solved(s, step)
    require_known(s, results, components)
    found = statistics.statistics(results, s.inputs, components)
    previous = None if step else previous_numbers(s, results, components)
    return cast(Statistics, head | found | {"previous": previous})


def previous_numbers(
    s: Session, results: pypsa.Network, components: list[Shown] | None
) -> PreviousNumbers | None:
    """Those of the run before, if it is about the same."""
    before = s.document.previous
    if before is None or s.solved is None:
        return None
    if s.shown_run(s.document) not in {None, s.document.own_run}:
        # A run of the sensitivity is compared with the others instead.
        return None
    if s.shown_in(before.solved) != s.shown_in(s.solved):
        return None
    n = s.shown_results(before.solved)
    # Another week, or other weights, would say nothing about what was changed.
    if not n.snapshot_weightings.equals(results.snapshot_weightings):
        return None
    found = statistics.statistics(n, s.inputs, components)
    if found["missing"]:
        return None
    return {
        "solved_at": before.solved_at,
        "total_cost": found["total_cost"],
        "objective": grid.to_json(before.solved.objective),
        "prices": found["prices"],
        "demand": found["demand"],
        "kept_as": s.with_run(before.run_key),
    }


@action(
    summary=lambda s, currency: (
        f"Set the currency to {currency}" if currency else "Remove the currency"
    )
)
def set_currency(
    s: Session,
    currency: Annotated[
        str | None, Field(max_length=20, description="Such as EUR, or null for none")
    ],
) -> dict[str, str | None]:
    """Say which currency all costs and prices of the network are in.

    It is only a name beside the numbers, and converts nothing. The file keeps it.
    `undo` does not take it back, so set it again instead.
    """
    name = (currency or "").strip() or None
    s.note("currency", name)
    return {"currency": name}


@action(tell=without_drawing)
def get_dispatch(
    s: Session,
    components: Chosen = None,
    bus_carrier: Annotated[
        str | None,
        Field(
            description="By default the one with the highest demand, also if the "
            "components have nothing at a bus of this kind"
        ),
    ] = None,
    start: Annotated[int, Field(ge=0, description="Number of a snapshot")] = 0,
    count: Annotated[int | None, Field(ge=1)] = None,
    points: Annotated[
        int, Field(ge=1, le=1000, description="Average more snapshots to this many")
    ] = 24,
    step: Step = None,
) -> Dispatch:
    """Get supply by carrier, demand and price over time.

    `unit` and `price_unit` say what is counted, such as MW or t/h.

    The price is the mean of the buses where the components are.
    """
    results, head = solved(s, step)
    require_known(s, results, components)
    found = statistics.dispatch(
        results,
        s.inputs,
        components,
        bus_carrier,
        start,
        count,
        points,
        order_of_all(s) if step is None else None,
    )
    return cast(Dispatch, head | found)


def order_of_all(s: Session) -> dict[tuple[str, str], float] | None:
    """One order for the results of all open networks, if there are several."""
    solved = [
        d.results_of(n, *s.shown_in(n))
        for d in s.documents
        for n in {id(n): n for n in (s.shown_solved(d), *d.runs.values()) if n}.values()
    ]
    return statistics.ranks(solved) if len(solved) > 1 else None


@action(tell=without_drawing)
def get_snapshot(
    s: Session,
    index: Annotated[int, Field(ge=0, description="Number of the snapshot")],
    limit: Annotated[int, Field(ge=1)] = 20,
    step: Step = None,
) -> SnapshotState:
    """Get flows and prices at one moment, the highest loadings and prices first."""
    results, head = solved(s, step)
    return cast(SnapshotState, head | statistics.snapshot_state(results, index, limit))


def tell_sensitivity(s: Session, answer: Any) -> Any:
    """`results` has all that is in `runs`."""
    told = without_drawing(s, answer)
    return told and {key: value for key, value in told.items() if key != "runs"}


def tell_workflow(s: Session, answer: Any) -> Any:
    """The stages stay as they are, since the agent changes them and sends them back."""
    told = flows.without_yaml(s, answer)
    return {**told, "last": without_drawing(s, told["last"])}


@action(tell=tell_sensitivity)
def get_sensitivity(s: Session) -> Sensitivity | None:
    """Compare the runs of the last run_sensitivity. None if there was none.

    `results` has the total cost, the mean price and the capacity of `technology` for
    each value. That is the varied one, or else the one that changes most. For a limit,
    it also has what one unit less of it costs. `message` says why a run has no
    solution. For any other number, use get_analysis with `runs` in `cases`.
    """
    info, batch = s.document.sweep_info(), s.document.batch
    if info is None or not isinstance(batch, Sweep):
        return None
    solved = {name: (n, s.shown_results(n)) for name, n in batch.solved.items()}
    first = next(iter(batch.solved.values()), s.network)
    return sensitivity(info, batch.setup, solved, s.inputs, s.shown_in(first)[1])


@action(tell=tell_workflow)
def get_workflow(
    s: Session,
    results: Annotated[
        bool, Field(description="Also compare the stages of the last run")
    ] = True,
) -> KnownWorkflow:
    """Get the stages that set_workflow has set, and what came of run_workflow.

    `last` has the total cost, the added capacity and the generation of each stage of
    the last run, and `message` says why one has no solution. For any other number, use
    get_analysis with `runs` in `cases`, or get_statistics after show_cases.
    """
    known = flows.describe(s.network, s.notes, bool(s.note_steps.get(flows.NOTE)))
    info, batch = s.document.workflow_info(), s.document.batch
    if not results or info is None or not isinstance(batch, flows.WorkflowRuns):
        return {**known, "last": None}
    solved = {name: s.shown_results(n) for name, n in batch.solved.items()}
    return {**known, "last": results_of(info, batch.stages, solved, s.inputs)}


class Explanation(Head, Explained):
    """What drives a result."""


@action(tell=without_drawing)
def explain_result(
    s: Session,
    components: Chosen = None,
    snapshot: Annotated[
        int | None,
        Field(ge=0, description="Number of a snapshot. By default the whole period"),
    ] = None,
    bus_carrier: Annotated[
        str | None,
        Field(description="Of the price, by default the one with the highest demand"),
    ] = None,
    step: Step = None,
) -> Explanation:
    """Find out why: what sets a price, and why something runs, stops or was built.

    For a bus, a load or nothing, it traces the price: which units would serve one more
    MWh there, whose costs add up to exactly that price, and which full lines keep
    cheaper supply away. For other components it also says why they run as they do: cost
    against price, curtailment, full lines, when storage charges and why, and for the
    whole period what pays for their capacity. Of a GlobalConstraint, such as a CO2
    limit, it gives the price: what one unit less would cost. The human sees the same in
    the panel `explain`, for what is selected at the time that the overview shows. Use
    this before you give a reason for any result, and do not guess one.
    """
    results, head = solved(s, step)
    require_known(s, results, components)
    chosen = components or None
    # The first call changes the results, which others read.
    facts(results)
    # An edit can come meanwhile, so this has a copy of what is needed of the inputs.
    colors = pypsa.Network()
    colors.c["carriers"].static = s.inputs.carriers.copy()
    return later(
        lambda: cast(
            Explanation,
            head | explain_kept(results, colors, chosen, bus_carrier, snapshot),
        )
    )


Where = Annotated[
    dict[str, list[str]] | None,
    Field(
        description=f"{WHERE}. The keys are those that `group_by` takes, such as "
        "`bus_carrier` for the energy carrier. Group by one of them to see its values"
    ),
]
ToCompare = Annotated[
    Cases | None,
    Field(
        description="Networks, runs, scenarios and periods to compare, by default "
        "those of the human, see show_cases"
    ),
]
InGroups = Annotated[
    list[GroupRef] | None,
    Field(
        description="With several networks: also all that belongs to these groups in "
        "each of them, where it can have other names"
    ),
]
GroupBy = Annotated[
    str,
    Field(
        description="carrier, type, bus_carrier, bus, name, or a column of the "
        "buses that groups them, such as country. Of results also new_or_existing: "
        "what the run has built (greenfield), expanded, or found there (brownfield). "
        "For energy and money also "
        "composite or composite_type, which leave out all else. network, run, "
        "scenario or period compares these"
    ),
]


@action(tell=without_drawing)
def get_analysis_choices(
    s: Session,
    source: Annotated[
        Source, Field(description="`inputs` needs no optimization")
    ] = "results",
    step: Step = None,
) -> AnalysisChoices:
    """List what get_analysis can show: metrics, groupings and values to filter by."""
    found, _ = compared(s, source, step)
    known = found.each_network
    return choices.choices(known, s.inputs, source, dimensions(s, source, step))


@action(tell=without_drawing)
def get_analysis(
    s: Session,
    metric: Metric,
    group_by: GroupBy = "carrier",
    split_by: Annotated[
        str | None, Field(description="Split each group further, like `group_by`")
    ] = None,
    where: Where = None,
    components: Chosen = None,
    limit: Annotated[
        int, Field(ge=1, description="Sum up all but the largest groups")
    ] = 20,
    in_groups: InGroups = None,
    cases: ToCompare = None,
    step: Step = None,
    per: RelativeTo = None,
    most_parts: Annotated[
        int, Field(ge=1, le=30, description="Like `limit`, for the parts of a split")
    ] = MOST_PARTS,
    lines: Lines = None,
    lines_by: LinesBy = None,
    second: Second = None,
    over_years: Annotated[
        bool,
        Field(
            description="Follow the values over the years, with the `group_by` pathway "
            "for one value of each. It takes all open networks with investment "
            "periods or a `year` in get_state, unless those in `cases` have several"
        ),
    ] = False,
) -> Analysis:
    """Compare a statistic between groups, such as costs by country and carrier.

    Energy of different kinds of bus, such as AC and heat, is added up unless `where`
    names one `bus_carrier`. energy_balance has supply and withdrawal as two `parts`,
    told apart by `side`, and withdrawal is negative. net_balance is their sum, in which
    what is stored and used again cancels out. What has another `unit`, such as tonnes
    of carbon among MWh, is left out and named in `other_units`: choose its
    `bus_carrier` to see it.
    Lines and transformers count in supply, withdrawal and capacities only if `where`
    names their `type`. In energy_balance they count where they bring energy from one
    group to another, and else with their losses.

    These describe the inputs, so they need no optimization and are never outdated:
    demand, available_energy (capacity times availability), installed_capacity,
    installed_storage, expansion_limit, availability, marginal_cost, investment_cost
    and installed_cost. Unlimited capacities, such as load shedding, are left out,
    except in expansion_limit. availability and the first two costs are plain means of
    the components. availability leaves out what is always available, and
    expansion_limit and investment_cost what cannot expand, and stores. The cost of a
    link is for 1 MW that it takes.

    With several networks, runs, scenarios or periods, each group has one entry for each
    `case`, and `notes` says what to know about them, such as different hours. They are
    never added up, except as `expected` and `total` of `cases`. Capacities have no
    `total`, and those that an optimization chose are the same in all scenarios. A
    missing value is null.

    With `over_years`, `years` has the year and the pathway of each `case`. Each run and
    scenario of a network with investment periods is a pathway, too.
    """
    is_whole = over_years and group_by == years.PATHWAY
    if over_years and group_by in set(DIMENSIONS):
        raise ActionError(
            f"Over the years, `group_by` cannot be {group_by}. Use pathway for a line "
            "for each network, run and scenario."
        )
    rows, head = compared(
        s,
        METRICS[metric].source,
        step,
        cases,
        in_groups,
        by=[group_by],
        money=any(METRICS[m].theme == "Money" for m in (metric, second) if m),
        over_years=over_years,
    )
    found = analysis.analyze(
        rows,
        s.inputs,
        metric,
        # All of them together are the same for any groups.
        "type" if is_whole else group_by,
        None if is_whole else split_by,
        where,
        components,
        limit,
        per=per,
        most_parts=most_parts,
        lines=lines,
        lines_by=lines_by,
        second=second,
    )
    if found["second"]:
        found["second"] = head | found["second"]
    if over_years:
        found["years"], notes = years.years_of(rows, s.pathways())
        found["notes"] += notes
        if is_whole:
            found = years.by_pathway(found, found["years"])
    return cast(Analysis, head | found)


@action(tell=without_drawing)
def get_analysis_over_time(
    s: Session,
    metric: MetricOverTime,
    split_by: GroupBy = "carrier",
    where: Where = None,
    components: Chosen = None,
    start: Annotated[int, Field(ge=0, description="Number of a snapshot")] = 0,
    count: Annotated[int | None, Field(ge=1)] = None,
    points: Annotated[
        int, Field(ge=1, le=1000, description="Average more snapshots to this many")
    ] = 24,
    sort: Annotated[
        bool, Field(description="Duration curves: each part from high to low")
    ] = False,
    in_groups: InGroups = None,
    cases: ToCompare = None,
    step: Step = None,
) -> AnalysisOverTime:
    """Follow energy_balance, supply, withdrawal, stored_energy, curtailment or price.

    It gives their values over time.

    energy_balance has an entry for each `side` of a part, and net_balance their sum.
    Or of the inputs, without a run: demand, available_energy, availability or
    marginal_cost. With several networks, scenarios or periods, each part has one entry
    for each `case`. `split_by` with one of these gives one line for each.
    """
    rows, head = compared(
        s,
        METRICS[metric].source,
        step,
        cases,
        in_groups,
        by=[split_by],
        money=METRICS[metric].theme == "Money",
    )
    found = over_time.over_time(
        rows,
        s.inputs,
        metric,
        split_by,
        where,
        components,
        start,
        count,
        points,
        sort,
    )
    return cast(AnalysisOverTime, head | found)


@action(tell=without_drawing)
def get_day_pattern(
    s: Session,
    metric: MetricOverTime,
    split_by: GroupBy = "carrier",
    part: Annotated[
        str | None, Field(description="Key of one part, by default the largest")
    ] = None,
    where: Where = None,
    components: Chosen = None,
    columns: Annotated[
        int, Field(ge=1, le=400, description="Average more days to this many")
    ] = 12,
    in_groups: InGroups = None,
    cases: ToCompare = None,
    step: Step = None,
) -> DayPattern:
    """Show how one part changes over the day and the year: rows are times of day.

    It has one case, by default the first that the human compares. For energy_balance
    it shows net_balance.
    """
    source = METRICS[metric].source
    rows, head = compared(s, source, step, cases, in_groups, single=cases is None)
    found = over_time.day_pattern(
        rows,
        s.inputs,
        metric,
        split_by,
        part,
        where,
        components,
        columns,
    )
    return cast(DayPattern, head | found)


@action(tell=without_drawing)
def get_energy_flows(
    s: Session,
    group_by: Annotated[
        str,
        Field(
            description="What the technologies are grouped by: carrier, type, "
            "new_or_existing, composite or a group of your own, but no place"
        ),
    ] = "carrier",
    where: Where = None,
    components: Chosen = None,
    most: Annotated[
        int, Field(ge=1, le=30, description="Sum up all but the largest technologies")
    ] = energy.MOST_FLOWS,
    in_groups: InGroups = None,
    cases: ToCompare = None,
    step: Step = None,
) -> EnergyFlows:
    """Follow the energy from its sources over each energy carrier to its uses.

    This is the Sankey diagram of show_statistics. Its `links` go from one node to
    another: from a technology to the energy carrier that it supplies, or from a carrier
    to what takes from it. A converter, such as an electrolysis, has both, and the
    difference goes to Losses, or comes from the surroundings, as in a heat pump. What
    a storage takes and gives back to the same carrier cancels out. It has one case, by
    default the first that the human compares. Energy and, with the `bus_carrier` of
    it in `where`, carbon in tonnes.
    """
    rows, head = compared(s, "results", step, cases, in_groups, single=cases is None)
    found = energy.energy_flows(rows, s.inputs, group_by, where, components, most)
    return cast(EnergyFlows, head | found)


@action()
def find_result_components(
    s: Session,
    where: Where = None,
    metric: Annotated[
        Metric | None, Field(description="Only components that have this metric")
    ] = None,
    components: Chosen = None,
    groups: Annotated[
        dict[str, list[str]] | None,
        Field(description="The groups of the chart, by what it is grouped by"),
    ] = None,
    in_groups: InGroups = None,
    cases: ToCompare = None,
    step: Step = None,
) -> list[Selected]:
    """Find the components behind a group of an analysis, for example to select them.

    `groups` is for example {"carrier": ["wind"]}, with the keys of get_analysis.
    """
    rows, _ = compared(
        s,
        METRICS[metric].source if metric else "results",
        step,
        cases,
        in_groups,
        by=groups or {},
    )
    return analysis.members(rows, metric, where, components, groups)


Span = Annotated[
    Literal["All", "Year", "Month", "Week", "Day"],
    Field(description="How much time to show at once, around `snapshot`"),
]
Moment = Annotated[
    int | None,
    Field(ge=0, description="Number of a snapshot. By default the whole period"),
]


def require_moment(results: pypsa.Network, snapshot: int | None) -> None:
    if snapshot is not None and snapshot >= len(results.snapshots):
        raise ActionError(f"There are only {len(results.snapshots)} snapshots.")


HOURS = {"Year": 8760, "Month": 730, "Week": 168, "Day": 24}


def require_span(results: pypsa.Network, span: str) -> None:
    """The views offer only spans that are shorter than the results."""
    if span == "All":
        return
    times, count = results.snapshots, len(results.snapshots)
    if isinstance(times, pd.DatetimeIndex) and count > 1:
        step = (times[-1] - times[0]).total_seconds() / 3600 / (count - 1)
        if step > 0 and 2 <= round(HOURS[span] / step) < count:
            return
    raise ActionError(f"The results are not longer than one {span.lower()}. Use All.")


def name_overview(
    s: Session, components: list[Shown] | None = None, **_: object
) -> str:
    if components is None:
        return "Show the overview"
    return f"Show the overview of {label(components) or 'the whole network'}"


@action(summary=name_overview, shows=lambda **_: "results")
def show_overview(
    s: Session,
    components: Annotated[
        list[Shown] | None,
        Field(
            description="Select these first, or nothing with an empty list. By default "
            "the selection stays"
        ),
    ] = None,
    view: Annotated[
        Literal["time", "technologies", "components"],
        Field(
            description="Below the network. time: supply, demand and price over time; "
            "technologies, components: a table of the results of each one"
        ),
    ] = "time",
    type: Annotated[
        ComponentType | None,
        Field(description="Only for components: go to the table of this type"),
    ] = None,
    drawing: Annotated[
        Drawing | None,
        Field(description="How to draw the network. By default as before"),
    ] = None,
    snapshot: Moment = None,
    span: Span = "All",
    explained: Annotated[
        bool | None,
        Field(
            description="Also say what drives these results, as explain_result does, "
            "above the chart or the table. By default as before"
        ),
    ] = None,
    all_prices: Annotated[
        bool | None,
        Field(
            description="With many energy carriers, list the mean price of each one, "
            "and not only of the main ones. By default as before"
        ),
    ] = None,
) -> ViewRequest:
    """Show the results to the human: the network with its flows, above their numbers.

    The overview always follows the selection. Its totals, chart and tables are those
    of the selected components, where a bus stands for everything at it, or of the whole
    network if nothing is selected. The chart over time has one energy carrier, the one
    with the highest demand. For another one, select it on its own first, or use
    show_statistics.
    """
    results, _ = solved(s, None)
    require_all(s, components)
    if type is not None:
        if view != "components":
            raise ActionError("`type` is only for the view components.")
        measured = CATALOGUE[type].measure is not None
        if not measured or grid.components(results, type).static.empty:
            raise ActionError(f"The overview has no results of the type {type}.")
    if view != "time" and span != "All":
        raise ActionError("`span` is only for the view time.")
    require_moment(results, snapshot)
    require_span(results, span)
    chosen = components
    if chosen is None:
        chosen = as_shown(s, s.chosen)
    # A constraint has no results of its own, so the overview does not follow it.
    chosen = [ref for ref in chosen if ref.type != "GlobalConstraint"]
    if type is not None and chosen:
        rows = facts(results).rows
        if type not in set(rows[covered(rows, chosen, whole=True)].type):
            raise ActionError(
                f"Nothing selected is of the type {type}. Give `components`, or an "
                "empty list for the whole network."
            )
    if components is not None:
        select_shown(s, components)
    return s.show(
        "show_overview",
        view=view,
        type=type,
        drawing=drawing,
        snapshot=snapshot,
        span=span,
        explained=explained,
        all_prices=all_prices,
    )


def name_play(
    s: Session, playing: bool | None = None, moving_arrows: bool | None = None
) -> str:
    if playing is not None:
        return "Play the results" if playing else "Pause"
    return "Let the arrows move" if moving_arrows else "Stop the arrows"


@action(summary=name_play)
def play_results(
    s: Session,
    playing: Annotated[
        bool | None,
        Field(
            description="Play the snapshots like a film, from the one that the views "
            "show, or pause it. By default as before"
        ),
    ] = None,
    moving_arrows: Annotated[
        bool | None,
        Field(
            description="Whether the arrows on the map move with the flow, while the "
            "overview shows one snapshot. They are faster where a line is closer to "
            "its limit. By default as before"
        ),
    ] = None,
) -> ViewRequest:
    """Play the results like a film, or let the arrows on the map move or rest.

    Everything else in the views stays as it is.
    """
    if playing is None and moving_arrows is None:
        raise ActionError("Give `playing` or `moving_arrows`.")
    results, _ = solved(s, None)
    if len(results.snapshots) < 2:
        raise ActionError("There is only one snapshot.")
    return s.show("play_results", playing=playing, moving_arrows=moving_arrows)


Chart = Annotated[
    Literal[
        "bars", "runs", "years", "time", "duration", "days", "map", "sankey", "table"
    ],
    Field(
        description="runs: a line for each group over the values of the sensitivity; "
        "years: a line for each pathway over the investment periods, or over the "
        "networks of different years, see set_pathways; "
        "time: values over time; duration: sorted from high to low; days: "
        "pattern by day and hour; map: a pie for each place; sankey: the energy flows "
        "from sources over energy carriers to uses, see get_energy_flows, only for "
        "energy_balance"
    ),
]


def check_chart(
    s: Session,
    shown: list[Shown],
    metric: Metric,
    chart: str,
    group_by: str | None,
    split_by: str | None,
    where: dict[str, list[str]] | None,
    cases: Cases | None = None,
    *,
    per: Per | None = None,
    most: int | None = None,
    lines: LineValue | None = None,
    lines_by: str | None = None,
    second: Metric | None = None,
    part: str | None = None,
    snapshot: int | None = None,
    span: str = "All",
) -> None:
    """Say what is wrong with a chart before the human sees it."""
    info = METRICS[metric]
    # The difference of two cases is a single map.
    is_difference = (cases or s.cases).difference is not None
    single = chart in {"days", "sankey"} or (chart == "map" and not is_difference)
    if chart == "runs":
        if info.source == "inputs":
            raise ActionError("The chart 'runs' is only for results.")
        if len(s.document.runs) < 2:
            raise ActionError(
                "The chart 'runs' needs at least two solved runs. See run_sensitivity."
            )
        if not isinstance(s.document.batch, Sweep):
            raise ActionError(
                "The chart 'runs' is only for a sensitivity. Stages of a workflow "
                "have no values between them, so show them as bars."
            )
    by = [group_by] if group_by else []
    is_over_years = chart == "years"
    if is_over_years and cases is not None and cases.difference is not None:
        raise ActionError("The chart 'years' shows values and no `difference`.")
    if is_over_years and group_by in set(DIMENSIONS):
        raise ActionError(f"The chart 'years' cannot be grouped by {group_by}.")
    rows, _ = compared(
        s,
        info.source,
        None,
        cases,
        by=by,
        single=single,
        over_years=is_over_years,
    )
    group, split_by = choices.usual_groups(
        metric,
        chart,
        group_by,
        split_by,
        choices.compares_composites(rows.each_network, metric, shown),
    )
    if chart == "sankey":
        if metric != energy.METRIC:
            raise ActionError("The chart 'sankey' is only for energy_balance.")
        if per is not None:
            raise ActionError("`per` is not for the chart 'sankey'.")
        energy.require_technologies(rows.each_network, group)
    if chart == "map" and metric == LIMIT_PRICE:
        raise ActionError("A limit has no place on a map. Choose another chart.")
    is_over_time = chart in {"time", "duration", "days"}
    if is_over_time and info.over_time is None:
        raise ActionError(f"'{metric}' has no values over time.")
    if split_by is not None and chart not in {"bars", "table", "map"}:
        raise ActionError("`split_by` is only for bars, table and map.")
    if (per or most) and is_over_time:
        raise ActionError("`per` and `most` are not for values over time.")
    if lines is not None and chart != "map":
        raise ActionError("`lines` is only for map.")
    if second is not None and chart != "map":
        raise ActionError("`second` is only for map.")
    if part is not None and chart != "days":
        raise ActionError("`part` is only for days.")
    if snapshot is not None or span != "All":
        if chart not in {"time", "duration"}:
            raise ActionError("`snapshot` and `span` are only for time and duration.")
        require_moment(rows.known.n, snapshot)
        require_span(rows.known.n, span)
        if info.source == "inputs" and span == "All":
            raise ActionError("For inputs, `snapshot` needs a `span`.")
        if chart == "duration" and span == "All":
            raise ActionError("With duration, `snapshot` needs a `span`.")
    if split_by is not None and not metrics.is_sum(info):
        raise ActionError(f"'{metric}' is no sum, so it cannot be split.")
    if group in set(DIMENSIONS) and chart in {"map", "days", "runs"}:
        raise ActionError(f"The chart '{chart}' cannot be grouped by {group}.")
    if split_by == group:
        raise ActionError("`split_by` must differ from `group_by`.")
    groupings = choices.choices(
        rows.each_network, s.inputs, info.source, dimensions(s, info.source, None)
    )["groupings"]
    if chart == "map" and group not in {g["key"] for g in groupings if g["is_place"]}:
        raise ActionError(f"'{group}' is no place on the map. Try `bus`.")
    for name, values in (where or {}).items():
        key = name.removeprefix(EXCEPT)
        if key != name and key in (where or {}):
            raise ActionError(f"Give `{key}` or `{name}` in `where`, not both.")
        found = {v["key"] for g in groupings if g["key"] == key for v in g["values"]}
        missing = [value for value in values if value not in found]
        # An unknown key is reported below, with those that there are.
        if missing and any(g["key"] == key and g["values"] for g in groupings):
            raise ActionError(f"There is no {key} '{missing[0]}'.")
        if any(g["key"] == key and not g["values"] for g in groupings):
            raise ActionError(f"Use `components` instead of {key} in `where`.")
    # Says what else is wrong with the arguments before the human sees it.
    is_limit = metric == LIMIT_PRICE
    chosen = [r for r in shown if is_limit or r.type != "GlobalConstraint"] or None
    analysis.analyze(
        rows,
        s.inputs,
        metric,
        "type" if is_over_years and group == years.PATHWAY else group,
        split_by,
        where,
        chosen,
        1,
        per=per,
        lines=lines,
        lines_by=lines_by,
        second=second,
    )
    if chart == "map" and len(rows.shown) > 1:
        raise ActionError("A map has room for the difference of two cases only.")
    if chart in {"time", "duration"}:
        over_time.over_time(
            rows, s.inputs, metric, group, where, chosen, 0, 1, 1, False
        )
    if chart == "days":
        pattern = over_time.day_pattern(
            rows, s.inputs, metric, group, part, where, chosen, 2
        )
        if len(pattern["days"]) < 2:
            raise ActionError("A pattern needs at least two days. Use time.")


def content_of(metric: Metric, chart: Chart, **_: object) -> Content:
    source = METRICS[metric].source
    if chart in {"map", "days", "sankey"}:
        return source
    return "compared inputs" if source == "inputs" else "compared results"


@action(
    summary=lambda s, metric, chart="bars", **_: (
        f"Show {METRICS[metric].label.lower()} ({chart})"
    ),
    shows=content_of,
)
def show_statistics(
    s: Session,
    metric: Metric,
    chart: Chart = "bars",
    group_by: Annotated[
        str | None,
        Field(
            description="As in get_analysis, by default carrier, bus for "
            "demand, or composite if only several of them are shown. The map needs a "
            "place, by default bus. Over the years it is by default pathway, for one "
            "line each, and with any other there is a chart for each pathway. Bars "
            "of energy_balance are by default grouped by bus_carrier and split by "
            "carrier"
        ),
    ] = None,
    split_by: Annotated[
        str | None,
        Field(
            description="Only for bars, table and map, like `group_by`. The circles "
            "of a map are by default split by carrier"
        ),
    ] = None,
    where: Annotated[
        dict[str, list[str]] | None,
        Field(
            description=f"{WHERE}. `bus_carrier` counts what is at the buses of that "
            "energy carrier. To let the other views follow, select it instead"
        ),
    ] = None,
    components: Annotated[
        list[Shown] | None,
        Field(
            description="Select these first, to show only them, or nothing with an "
            "empty list, to show the whole network. By default the selection stays"
        ),
    ] = None,
    per: RelativeTo = None,
    most: Most = None,
    lines: Lines = None,
    lines_by: LinesBy = None,
    second: Second = None,
    part: Annotated[
        str | None,
        Field(description="Only for days: the group to show, by default the largest"),
    ] = None,
    snapshot: Moment = None,
    span: Span = "All",
    save_csv: Annotated[
        bool, Field(description="Only for table: also download it for the human")
    ] = False,
) -> ViewRequest:
    """Show a chart of any statistic to the human. This replaces their choices there.

    Like the overview, it shows only what is selected, where a bus stands for everything
    at it. But a click of the human on a mark of the chart selects what is behind it
    without changing the chart. `components` of `view` in get_state has what it shows.
    Bars, table, time and duration compare the networks, runs, scenarios and periods of
    show_cases, so choose them first. Map, days and sankey show the first of them, and
    the chart `runs` the first network, scenario and period in each run. The chart
    `years` takes all periods and all networks with a year, unless several networks or
    periods are chosen.
    Metrics of the inputs, see get_analysis, need no results. They open in Prepare.
    A map of means, such as `price`, shows one energy carrier: that of `bus_carrier` in
    `where`, or else, of those with a value, the one with the most buses.
    To read the numbers yourself, use get_analysis or get_analysis_over_time.
    """
    if save_csv and chart != "table":
        raise ActionError("`save_csv` is only for table.")
    require_all(s, components)
    shown = components
    if shown is None:
        shown = as_shown(s, s.shown_in_charts())
    check_chart(
        s,
        shown,
        metric,
        chart,
        group_by,
        split_by,
        where,
        per=per,
        most=most,
        lines=lines,
        lines_by=lines_by,
        second=second,
        part=part,
        snapshot=snapshot,
        span=span,
    )
    if components is not None:
        select_shown(s, components)
    return s.show(
        "show_statistics",
        metric=metric,
        chart=chart,
        # The GUI has the same defaults, and they go on to follow what is selected.
        group_by=group_by,
        split_by=split_by,
        where=where or {},
        components=[{"type": c.type, "name": c.name} for c in shown],
        per=per,
        most=most,
        lines=lines,
        lines_by=lines_by,
        second=second,
        part=part,
        snapshot=snapshot,
        span=span,
        save_csv=save_csv,
    )
