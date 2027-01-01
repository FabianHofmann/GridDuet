"""Charts of a report that compare networks, or runs of a sensitivity or workflow.

All other charts ask for their numbers each time. These keep the answer, see `kept.py`.
"""

from typing import Any, NotRequired, TypedDict, cast

from pydantic import TypeAdapter

from gridduet.core import parts
from gridduet.core.batch import PROCESS
from gridduet.core.grid import ActionError, Json
from gridduet.core.parts import Cases, ShownCases
from gridduet.core.session import Session, require_runs
from gridduet.core.sweep import SweepInfo
from gridduet.features.results import choices, years
from gridduet.features.results.actions import (
    check_chart,
    compared,
    get_analysis,
    get_analysis_over_time,
    get_energy_flows,
    networks_of,
)
from gridduet.features.results.analysis import Analysis
from gridduet.features.results.choices import AnalysisChoices
from gridduet.features.results.flows import MOST_FLOWS, EnergyFlows
from gridduet.features.results.metrics import METRICS, Metric, is_sum
from gridduet.features.results.over_time import AnalysisOverTime
from gridduet.features.results.report import kept as keeping
from gridduet.features.results.report.blocks import NewBlock
from gridduet.features.results.report.kept import Kept, Mark

LIMITS = {"bars": 25, "runs": 12, "years": 12, "table": 500, "map": 2000}
"""How many groups each chart has, as in `state.ts`."""
POINTS = 300
"""Over time. A chart in a report is not wider."""
DIGITS = 6
"""That are kept of each value over time, because there are many."""


class ChartAnswer(TypedDict):
    """All that is needed to draw the chart again. `analysis` has the numbers of bars,
    runs and table, and `over_time` those of time and duration."""

    choices: AnalysisChoices
    """Only the metric of the chart, without groupings."""
    group_by: str
    split_by: str | None
    cases: ShownCases
    sensitivity: SweepInfo | None
    """What the axis of the chart `runs` stands for."""
    analysis: Analysis | None
    over_time: AnalysisOverTime | None
    flows: NotRequired[EnergyFlows | None]
    """Those of the chart sankey."""


ANSWER = TypeAdapter[ChartAnswer](ChartAnswer)


class KeptChart(Kept):
    key: str
    compares: list[str]
    runs: list[str]
    all_runs: bool
    """It has all of the runs, so it takes all of the next ones, too."""
    subtracts_run: bool
    """The first one."""
    reference: int | None
    """Which of the networks is subtracted from the others."""
    over: str | None
    answer: dict[str, Any]


class ChartFreshness(keeping.Freshness):
    key: str
    """Another one whenever its numbers were renewed."""
    compares: list[str]
    """The names of its networks, runs, scenarios and periods."""
    over: str | None
    """What the chart `runs` varies."""


def read(s: Session, stored: Json | None) -> ChartFreshness | None:
    if stored is None:
        return None
    known = KeptChart.model_validate(stored)
    fresh = keeping.freshness(s, known)
    if not fresh["missing"]:
        ids = [id_ for id_ in fresh["ids"] if id_ is not None]
        fresh["missing"] = gone(known, run_names(s, ids))
    return {
        **fresh,
        "key": known.key,
        "compares": known.compares,
        "over": known.over,
    }


def gone(known: KeptChart, now: list[str]) -> str:
    """Says which of its runs is not there any more, unless it takes all there are."""
    first = known.runs[:1] if known.subtracts_run else []
    needed = first if known.all_runs else known.runs
    left = [run for run in needed if run not in now]
    return f"There is no run {left[0]} any more. Choose others." if left else ""


def run_names(s: Session, ids: list[int]) -> list[str]:
    documents = [s.require_network(id_) for id_ in ids or [s.document.id]]
    return list(dict.fromkeys(name for d in documents for name in d.runs))


def metric_of(block: NewBlock) -> Metric:
    if block.metric is None:
        raise ActionError("A chart needs a `metric`, as in show_statistics.")
    return block.metric


def to_keep(
    s: Session, block: NewBlock, known: KeptChart | None = None
) -> Cases | None:
    """What a chart compares if it has to keep its numbers, or None if it follows each
    run. `known` is what it has kept, to ask the same networks and runs again."""
    own = s.document.id
    is_input = METRICS[metric_of(block)].source == "inputs"
    cases = (block.cases or Cases()).model_copy(deep=True)
    if known is not None:
        cases.networks = keeping.require(s, known)
        if known.reference is not None:
            cases.reference = cases.networks[known.reference]
        now = run_names(s, cases.networks)
        if missing := gone(known, now):
            raise ActionError(missing)
        if known.all_runs:
            first = known.runs[:1] if known.subtracts_run else []
            cases.runs = list(dict.fromkeys([*first, *now]))
    if block.group_by == "network" and len(cases.networks) < 2:
        others = [document.id for document in s.documents]
        cases.networks = list(dict.fromkeys([*(cases.networks or [own]), *others]))
        if len(cases.networks) < 2:
            raise ActionError("Open another network to compare it with.")
    if block.chart == "years":
        known_years = {d.id: d.network for d in s.documents}
        cases = years.over_years(known_years, s.pathways(), cases)
    if is_input:
        cases.runs = []
    elif "runs" in {block.chart, f"{block.group_by}s"} and len(cases.runs) < 2:
        now = run_names(s, cases.networks)
        if not now and block.group_by == "run":
            raise ActionError("There are no runs to compare. See run_sensitivity.")
        cases.runs = list(dict.fromkeys([*cases.runs, *now]))
    require_runs([s.require_network(id_) for id_ in cases.networks or [own]], cases)
    # Without its network, a chart over the years has all networks with a year.
    if cases.networks == [own] and not (block.chart == "years" and cases.runs):
        cases.networks = []
    if cases.networks and not cases.runs and not is_input and known is None:
        # A run that one of them shows stays, whatever the views show later.
        documents = [s.require_network(id_) for id_ in cases.networks]
        shown = [(d, s.shown_run(d)) for d in documents]
        runs = [run for d, run in shown if run and keeping.uses_batch(d, [run])]
        cases.runs = list(dict.fromkeys(runs))
    if not cases.networks and not cases.runs:
        return None
    if block.chart == "days":
        raise ActionError(
            "A day pattern has room for one case, the one that the views show. Leave "
            "out `networks` and `runs`, or choose another chart."
        )
    is_several = max(len(cases.networks), len(cases.runs)) > 1
    if block.chart == "map" and cases.difference is None and is_several:
        raise ActionError("A map has room for one case, or the `difference` of two.")
    if block.chart == "sankey" and is_several:
        raise ActionError("A Sankey diagram has room for one case.")
    if block.chart == "runs":
        if cases.networks:
            raise ActionError("The chart 'runs' shows the runs of one network.")
        found = parts.first(cases)
        difference = "run" if cases.difference == "run" else None
        cases = found.model_copy(update={"runs": cases.runs, "difference": difference})
    return pin(s, cases, is_input)


def with_own_years(s: Session, block: NewBlock) -> NewBlock:
    """A chart over the years that keeps no numbers has only those of its network, also
    after others were opened."""
    if block.chart != "years":
        return block
    cases = (block.cases or Cases()).model_copy(update={"networks": [s.document.id]})
    return block.model_copy(update={"cases": cases})


def pin(s: Session, cases: Cases, is_input: bool) -> Cases:
    """Its numbers stay those of this scenario and period, whatever the views show."""
    networks = networks_of(s, "inputs" if is_input else "results", None)
    if not networks.keys() & (cases.networks or [s.document.id]):
        return cases
    used = s.compared_in(networks, cases)
    names = ("scenarios", "expected", "periods", "total")
    return cases.model_copy(update={name: getattr(used, name) for name in names})


def settle(s: Session, block: NewBlock, known: KeptChart | None = None) -> Json:
    """The cases that a chart is stored with, and its numbers if it keeps them."""
    cases = to_keep(s, block, known)
    if cases is None:
        return {"cases": without_others(block.cases), "kept": None}
    # The ids of the networks are gone with the session.
    stored = cases.model_copy(update={"networks": [], "reference": None})
    with keeping.own_results(s):
        kept = keep(s, block, cases)
    return {
        "cases": stored.model_dump(mode="json"),
        "kept": kept.model_dump(mode="json"),
    }


def keep(s: Session, block: NewBlock, cases: Cases) -> KeptChart:
    metric, chart, by = metric_of(block), block.chart, block.group_by
    source, shown = METRICS[metric].source, block.components or None
    in_groups = block.in_groups
    rows, _ = compared(
        s, source, None, cases, in_groups, by=[by], over_years=chart == "years"
    )
    group, split = choices.usual_groups(
        metric,
        chart,
        by,
        block.split_by,
        choices.compares_composites(rows.each_network, metric, shown),
    )
    found, over_time, flows = None, None, None
    common: Json = {
        "where": block.where,
        "components": shown,
        "in_groups": in_groups,
        "cases": cases,
    }
    if chart == "map":
        split = split or "carrier" if is_sum(METRICS[metric]) else None
    if chart in LIMITS:
        # Of a split, the parts are those that a chart can have too many of.
        most = {} if block.most is None else {"most_parts": block.most}
        is_all = split or chart == "map" or block.most is None
        limit = LIMITS[chart] if is_all else cast(int, block.most) + 1
        found = get_analysis(
            s,
            metric,
            group,
            split_by=split,
            per=block.per,
            lines=block.lines,
            lines_by=block.lines_by,
            second=block.second,
            over_years=chart == "years",
            **{"limit": limit} | (most if split else {}) | common,
        )
    elif chart == "sankey":
        flows = get_energy_flows(s, group, most=block.most or MOST_FLOWS, **common)
    else:
        over_time = get_analysis_over_time(
            s, metric, group, points=POINTS, sort=chart == "duration", **common
        )
    known = choices.choices(rows.each_network, s.inputs, source)
    known["metrics"] = [one for one in known["metrics"] if one["key"] == metric]
    known["groupings"] = []
    used = s.compared_in(networks_of(s, source, None), cases)
    if source == "inputs":
        used.runs = []
    info = s.document.sweep_info() if chart == "runs" else None
    answer: ChartAnswer = {
        "choices": known,
        "group_by": group,
        "split_by": split,
        "cases": used.model_dump(),  # type: ignore[typeddict-item]
        "sensitivity": info,
        "analysis": found,
        "over_time": over_time,
        "flows": flows,
    }
    dumped = ANSWER.dump_python(answer, mode="json")
    ids = cases.networks or [s.document.id]
    names = s.names()
    several = [
        [names[id_] for id_ in cases.networks],
        cases.runs,
        [*cases.scenarios, *(["the expected value"] if cases.expected else [])],
        [*map(str, cases.periods), *(["all periods"] if cases.total else [])],
    ]
    reference = used.reference if cases.networks else None
    return KeptChart(
        process=PROCESS,
        marks=[mark(s, id_, cases, source == "inputs") for id_ in ids],
        key=keeping.new_id(),
        compares=[name for each in several for name in each],
        runs=cases.runs,
        # A single one was chosen, or is what the views showed.
        all_runs=len(cases.runs) > 1
        and set(cases.runs) == set(run_names(s, cases.networks)),
        subtracts_run=cases.difference == "run",
        reference=ids.index(reference) if reference in ids else None,
        over=None if info is None else info["title"],
        answer=dumped if over_time is None else shorten(dumped),
    )


def mark(s: Session, id_: int, cases: Cases, is_input: bool) -> Mark:
    document = s.require_network(id_)
    if is_input:
        return keeping.mark(s, document, "inputs")
    runs = [run for run in cases.runs if run in document.runs]
    is_batch = keeping.uses_batch(document, runs or [s.shown_run(document)])
    return keeping.mark(s, document, "runs" if is_batch else "results")


def shorten(value: Any) -> Any:
    """Round all numbers in JSON."""
    if isinstance(value, dict):
        return {key: shorten(one) for key, one in value.items()}
    if isinstance(value, list):
        return [shorten(one) for one in value]
    return float(f"{value:.{DIGITS}g}") if isinstance(value, float) else value


def without_others(cases: Cases | None) -> Json | None:
    """What a chart that follows each run is stored with."""
    if cases is None:
        return None
    left = cases.model_copy(update={"networks": [], "runs": [], "reference": None})
    if left.difference in {"network", "run"}:
        left.difference = None
    return None if left == Cases() else left.model_dump(mode="json")


def check(s: Session, block: NewBlock, cases: Cases | None) -> None:
    if cases is None:
        return ask(s, block, with_own_years(s, block).cases or Cases())
    with keeping.own_results(s):
        ask(s, block, cases)


def ask(s: Session, block: NewBlock, cases: Cases) -> None:
    info = METRICS[metric_of(block)]
    named = (block.where or {}).get("bus_carrier", [])
    has_several = s.network.buses.carrier.nunique() > 1
    if block.chart == "map" and not is_sum(info) and has_several and len(named) != 1:
        # Such as the prices of power and of hydrogen, which share no scale.
        raise ActionError(
            f"Name one `bus_carrier` in `where` for a map of {block.metric}."
        )
    names = ("metric", "chart", "group_by", "split_by", "where", "per", "most")
    check_chart(
        s,
        block.components or [],
        cases=cases,
        **{
            name: getattr(block, name)
            for name in (*names, "lines", "lines_by", "second", "part")
        },
    )
