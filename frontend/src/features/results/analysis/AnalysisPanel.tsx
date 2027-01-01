import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { callAction } from "../../../core/api";
import { INPUT_METRICS, type Analysis as Answer, type AnalysisChoices, type CaseYear, type ChartAnswer, type GroupRef, type Ref, type SessionState, type Shown, type ShownCases, type ShowStatisticsArgs } from "../../../core/generated";
import { batchOf, caseChoices } from "../../../core/cases";
import { visible } from "../../../core/colors";
import { refKey } from "../../../core/catalogue";
import { setPlaying, showMoment } from "../../../core/moment";
import { useRequest } from "../../../core/opened";
import { act, chooseInChart, inputsVersion, useResultsReady, useStore } from "../../../core/store";
import { isAmong, startMark, useMarks } from "../../../core/marks";
import { chosenOf } from "../../../core/chosen";
import { SourceContext, useSource, type Source } from "../source";
import { spans, type Span } from "../spans";
import { TimeBar } from "../TimeBar";
import { PathwayTable } from "./PathwayTable";
import { RunsView } from "./RunsView";
import { SankeyView } from "./SankeyView";
import { useResult } from "../useResult";
import { BarChart } from "./BarChart";
import { casesOf, forReport, isSame, references } from "./compared";
import { DayPatternView, TimeView } from "./TimeViews";
import { Filter } from "./Filter";
import { number, scaleOf, show } from "./numbers";
import { AddedUp, Key, NOTHING, Notes, OtherUnits, RelativeTo, Tooltip, useEmpty, type IsMarked, type OnPick, type OnTip, type ShownTip, type Tip } from "./parts";
import { useScope } from "../../../core/scope";
import { EmptyNote } from "./EmptyNote";
import { entriesOf, hasSides } from "./sides";
import { useChosenLimits } from "../../../core/useChosen";
import { canGroup, follow, groupingsOf, fitsPer, fitsView, LIMIT_PRICE, isApart, lineGroups, LINES, LINES_BY, MOST, onOneCarrier, partOf, questionOf, RELATIVE, resolve, restart, secondsOf, useChange, useSetup, VIEWS, type LineValue, type Metric, type Per, type Resolved, type View } from "./state";
import { haveYears, PATHWAY } from "./years";
import { YearsView } from "./YearsView";
import { useTold } from "../../../core/view";
import { AddToReport } from "../report/AddToReport";
import { InputTimeBar } from "./InputTimeBar";
import { AnalysisTable, saveCsv } from "./AnalysisTable";
import "./analysis.css";

const PieMap = lazy(() => import("./PieMap"));

const THEMES = ["Energy", "Capacity", "Money"] as const;
/** Groups that a colour can tell apart. */
const COLOURED = ["carrier", "type", "bus_carrier", "new_or_existing"];
const NEEDS_PRICES = ["price", "revenue", "market_value", LIMIT_PRICE];
const NOT_OF_STORES: string[] = ["capacity", "capacity_added", "installed_capacity"];
const NEEDS_EXPANSION = ["expansion_limit", "investment_cost"];
const ACCENT = "var(--accent)";
/** More of them would fill the line above the chart. */
const MOST_TOTALS = 4;

export default function AnalysisPanel() {
  return <Statistics source="results" />;
}

export function Statistics({ source }: { source: Source }) {
  return (
    <SourceContext value={source}>
      <Panel />
    </SourceContext>
  );
}

function Panel() {
  const source = useSource();
  const isInput = source === "inputs";
  const network = useStore((s) => s.session!.network.id);
  const setup = useSetup();
  useEffect(() => {
    if (setup.network !== network)
      restart(source, network, (id) => useStore.getState().session!.networks.some((one) => one.id === id));
  }, [network, setup.network]);
  const take = async (request: ShowStatisticsArgs) => {
    // Not the selection, which may belong to the next request once a file is ready.
    const components = request.components ?? [];
    const only = chosenOf(
      { selection: components, selected_groups: [], selected_components: components },
      useStore.getState().items,
    ).refs ?? (request.metric === LIMIT_PRICE && components.length ? components : null);
    const setup = follow(source, network, request, only);
    if (!isInput) {
      setPlaying(false);
      void showMoment(request.snapshot ?? null);
    }
    if (!request.save_csv) return;
    const choices = await callAction("get_analysis_choices", { source });
    const resolved = resolve(setup, choices, only);
    const { cases } = caseChoices(useStore.getState().session!, !isInput);
    const question = questionOf(resolved, only, casesOf(cases, "table", resolved.metric).cases);
    const in_groups = groupsIn(useStore.getState().session!, only, cases.networks.length);
    saveCsv(await callAction("get_analysis", { ...question, in_groups }), question.split_by !== null);
  };
  const isReady = useResultsReady();
  useRequest("show_statistics", take, {
    // The other tab takes the others, once it opens.
    accepts: ({ metric }) => INPUT_METRICS.includes(metric) === isInput,
    isApart: true,
    ready: isInput || isReady,
  });
  return (
    <section className="analysis" aria-label={isInput ? "Statistics of the inputs" : "Statistics"}>
      {setup.network === network && <Loaded key={network} />}
    </section>
  );
}

function Loaded() {
  const { refs } = useScope().shown;
  const { data } = useResult("get_analysis_choices", { source: useSource() });
  const limits = useChosenLimits(true);
  const isOfLimits = useSetup().metric === LIMIT_PRICE;
  return data && <Analysis choices={data} only={(isOfLimits && limits) || refs} />;
}

function Analysis({ choices, only }: { choices: AnalysisChoices; only: Shown[] | null }) {
  const isInput = useSource() === "inputs";
  const chosen = useSetup();
  const items = useStore((s) => s.items);
  const session = useStore((s) => s.session!);
  const resolved = resolve(chosen, choices, only);
  const asked = caseChoices(session, !isInput).cases;
  // Over the years, a single network is only what the other views show, and the chart has all with a year.
  const wanted = resolved.view === "years" && asked.networks.length < 2 && asked.periods.length < 2 ? { ...asked, networks: [] } : asked;
  const { bus_carrier: _, ...others } = resolved.where;
  const byCarrier = { ...resolved, where: others, lines: null, linesBy: null, second: null, most: null, view: "bars" as const, groupBy: "bus_carrier" as const, splitBy: null };
  const known = useKnownCarriers(isApart(resolved) ? questionOf(byCarrier, only, casesOf(wanted, "map", resolved.metric).cases, true) : null);
  const setup = onOneCarrier(resolved, only, items, known);
  const networks = useStore((s) => s.session!.networks);
  const { cases, note } = casesOf(wanted, setup.view, setup.metric, networks, batchOf(session));
  const inGroups = groupsIn(session, only, setup.view === "years" ? networks.length : cases.networks.length);
  const [tip, setTip] = useState<ShownTip | null>(null);
  const onTip = useCallback<OnTip>(
    (event: { clientX: number; clientY: number } | null, content?: Tip) =>
      setTip(event && content ? { ...content, x: event.clientX, y: event.clientY } : null),
    [],
  );
  // A mark that is gone cannot say that the pointer has left it.
  useEffect(() => setTip(null), [chosen, only]);
  const [isEmpty, setEmpty] = useState(false);

  // The sorted values of a part of the time begin at the chosen moment.
  const usesTime = setup.view === "time" || (setup.view === "duration" && chosen.span !== "All");
  useTold("statistics", {
    metric: setup.metric.key,
    chart: setup.view,
    group_by: setup.view === "map" ? setup.place : setup.groupBy,
    split_by: ["bars", "table", "map"].includes(setup.view) ? setup.splitBy : null,
    where: setup.where,
    per: setup.second && !cases.difference ? null : setup.per,
    most: setup.most,
    lines: setup.lines,
    lines_by: setup.linesBy,
    second: cases.difference ? null : setup.second,
    components: only,
    span: chosen.span,
    part: partOf(chosen, only),
    // Results share a moment, which the bar below them tells.
    ...(isInput && usesTime && chosen.span !== "All" ? { snapshot: chosen.at } : {}),
  });
  const isUnknown = isUnpriced(setup, choices);

  return (
    <>
      <Metrics choices={choices} current={setup.metric.key} />
      <div className="analysis-main">
        <Controls choices={choices} setup={setup} only={only} cases={cases} wanted={wanted} inGroups={inGroups} />
        {!isUnknown && isEmpty && <EmptyNote setup={setup} />}
        {note && !isUnknown && <p className="muted" role="note" aria-label="Cases">{note}.</p>}
        {setup.view === "years" && <PathwayTable />}
        <ChartView
          choices={choices}
          setup={setup}
          only={only}
          wanted={wanted}
          inGroups={inGroups}
          hint="Click a time to see it in the overview, too"
          onTip={onTip}
          onEmpty={setEmpty}
        />
        {usesTime && (isInput ? <InputTimeBar snapshots={choices.snapshots} /> : <TimeBar />)}
      </div>
      <Tooltip tip={tip} />
    </>
  );
}

/** The energy carriers with a value, from a question grouped by them, or none until the answer comes. */
function useKnownCarriers(question: ReturnType<typeof questionOf> | null) {
  const results = useStore((s) => s.results);
  const version = useStore((s) => inputsVersion(s.session!));
  const asked = JSON.stringify(question);
  const [known, setKnown] = useState<{ asked: string; carriers: string[] }>({ asked: "", carriers: [] });
  useEffect(() => {
    if (question === null) return;
    let isCurrent = true;
    // The chart says if it fails.
    callAction("get_analysis", question)
      .then(({ groups }) => isCurrent && setKnown({ asked, carriers: groups.map(({ key }) => key) }))
      .catch(() => undefined);
    return () => {
      isCurrent = false;
    };
  }, [asked, results, version]);
  return known.asked === asked ? known.carriers : [];
}

const isUnpriced = (setup: Resolved, choices: AnalysisChoices) =>
  NEEDS_PRICES.includes(setup.metric.key) && !choices.has_prices;

/** The groups that were picked as a whole, if the chart compares several networks. */
const groupsIn = ({ charted, selected_groups }: SessionState, only: Shown[] | null, count: number) =>
  only && count > 1 ? (charted ? charted.selected_groups : selected_groups) : null;

/** One chart, as its choices describe it. */
export function ChartView(props: {
  choices: AnalysisChoices;
  setup: Resolved;
  only: Shown[] | null;
  /** The scenarios and periods, as far as the chart has room for them. */
  wanted: ShownCases;
  /** What is selected as a whole, which can have other members in another network. */
  inGroups?: GroupRef[] | null;
  /** What a click on a time does. Nothing without it. */
  hint: string | null;
  onMoment?: () => void;
  /** What a report has kept of other networks or runs, which may be gone. */
  kept?: ChartAnswer;
  /** Whether it is part of a page that can become a file. */
  isFixed?: boolean;
  onTip: OnTip;
  onEmpty: (isEmpty: boolean) => void;
}) {
  const { choices, setup, only, wanted, inGroups = null, hint, onMoment, kept, isFixed = false, onTip, onEmpty } = props;
  const { view } = setup;
  const hasResults = useStore((s) => s.results !== null);
  const isInput = useSource() === "inputs";
  const batch = useStore((s) => batchOf(s.session!));
  const networks = useStore((s) => s.session!.networks);
  const last = useStore((s) => s.session!.sensitivity);
  const sensitivity = kept ? kept.sensitivity : last;
  const { cases, problem } = kept ? { cases: kept.cases, problem: null } : casesOf(wanted, view, setup.metric, [], batch);
  const filter = { where: setup.where, components: only, in_groups: inGroups };

  /** Select the components behind a mark. The rest of the small groups has no name. */
  const pickBy = (groupBy: string, splitBy: string | null, metric: Metric = setup.metric.key): OnPick => {
    return (group, part, add) => {
      const groups: Resolved["where"] = {};
      if (group !== null) groups[groupBy] = [group].flat();
      if (part !== null && splitBy) groups[splitBy] = [part];
      pick(groups, add, metric);
    };
  };
  const pick = (groups: Resolved["where"], add: boolean, metric: Metric = setup.metric.key) => {
    if (Object.values(groups).flat().includes(OTHER)) return;
    // Of what was kept, only the components can still be there.
    if (kept && (CASES.some((key) => key in groups) || !(hasResults || isInput))) return;
    const question = { metric, ...filter, cases: kept ? null : { ...cases, difference: null }, groups };
    const labels = Object.entries(groups).map(([by, keys]) => {
      const known = choices.groupings.find(({ key }) => key === by)?.values;
      const names = keys.map((key) => known?.find((value) => value.key === key)?.label || key || "no name");
      return names.length > 1 ? `${names[0]} and ${names.length - 1} more` : names[0];
    });
    let done: ReturnType<typeof startMark>;
    let refs: Ref[] = [];
    chooseInChart(async () => {
      done = startMark({ groups, label: labels.join(", ") }, add);
      const found = (await callAction("find_result_components", question)) as Ref[];
      // Another network can have components that the shown one has not.
      const known = new Set(useStore.getState().items.map(refKey));
      refs = found.filter((ref) => known.has(refKey(ref)));
      return refs;
    }, add, (selection) => done(refs, selection));
  };

  if (problem) return <p className="muted">{problem}</p>;
  if (isUnpriced(setup, choices))
    return (
      <p className="muted">
        Unknown. A run finds no prices if units are on or off, or built as a whole.
      </p>
    );
  const time = { setup, filter, cases, snapshots: choices.snapshots, onTip, onEmpty };
  if (view === "runs" && sensitivity)
    return (
      <RunsView
        setup={setup}
        filter={filter}
        cases={cases}
        sensitivity={sensitivity}
        onRun={kept ? undefined : (name) => void act("show_cases", { runs: [name] })}
        onPick={pickBy(setup.groupBy, null)}
        onTip={onTip}
        onEmpty={onEmpty}
      />
    );
  if (view === "years") {
    if (!kept && !haveYears(networks))
      return <p className="muted">There is only one year to show. Open one network for each year, or use one with several investment periods.</p>;
    return (
      <YearsView
        setup={setup}
        filter={filter}
        cases={cases}
        isFixed={isFixed}
        onYear={kept ? undefined : (place) => void act("show_cases", casesAt(place, cases))}
        onPick={pickBy(setup.groupBy, null)}
        onTip={onTip}
        onEmpty={onEmpty}
      />
    );
  }
  if (view === "sankey") return <SankeyView setup={setup} filter={filter} cases={cases} isFixed={isFixed} onPick={pick} onTip={onTip} onEmpty={onEmpty} />;
  if (view === "days") return <DayPatternView {...time} />;
  if (view === "time" || view === "duration")
    return (
      <TimeView
        key={view}
        {...time}
        isSorted={view === "duration"}
        hint={hint}
        onMoment={onMoment}
        onPick={pickBy(setup.groupBy, null)}
      />
    );
  return <Comparison setup={setup} filter={filter} cases={cases} pickBy={pickBy} isFixed={isFixed} withLines={!kept} onTip={onTip} onEmpty={onEmpty} />;
}

/** Show the year of a point, and go on comparing what was compared. */
function casesAt({ network, year, is_period, run, scenario }: CaseYear, { networks, periods, runs, scenarios }: ShownCases) {
  const first = <T,>(one: T, all: T[]) => (all.length > 1 ? [one, ...all.filter((other) => other !== one)] : [one]);
  return {
    networks: first(network, networks),
    ...(run ? { runs: first(run, runs) } : {}),
    ...(scenario ? { scenarios: first(scenario, scenarios) } : {}),
    ...(is_period ? { periods: first(year, periods) } : {}),
  };
}

/** Groups that are a case and no components. */
const CASES = ["network", "run", "scenario", "period"];

/** The key that the server gives to what it sums up. */
const OTHER = "\0other";

function Metrics({ choices, current }: { choices: AnalysisChoices; current: string }) {
  const change = useChange();
  const { splitOf } = useSetup();
  return (
    <div className="metrics" role="group" aria-label="Statistic">
      {THEMES.map((theme) => (
        <div key={theme}>
          <h3>{theme}</h3>
          {choices.metrics
            .filter((metric) => metric.theme === theme)
            .map(({ key, label }) => (
              <button
                data-agent="show_statistics.metric"
                key={key}
                aria-pressed={key === current}
                onClick={() => change({ metric: key, part: null, ...(splitOf && splitOf !== key ? { splitBy: null, splitOf: null } : {}) })}
              >
                {label}
              </button>
            ))}
        </div>
      ))}
    </div>
  );
}

function Controls(props: { choices: AnalysisChoices; setup: Resolved; only: Shown[] | null; cases: ShownCases; wanted: ShownCases; inGroups: GroupRef[] | null }) {
  const { choices, setup, only, cases, wanted, inGroups } = props;
  const change = useChange();
  const chosen = useSetup();
  const { span } = chosen;
  const { snapshots } = choices;
  const { view, metric } = setup;
  const isMap = view === "map";
  const options = groupingsOf(metric, choices).filter((one) => canGroup(view, one));
  const networks = useStore((s) => s.session!.networks);
  const batch = useStore((s) => batchOf(s.session!));
  const isSweep = useStore((s) => s.session!.sensitivity !== null);
  // A map shows a difference, but not all of its cases.
  const subtracted = view === "years" ? [] : references(isMap ? wanted : cases, networks, batch);
  const difference = isMap ? wanted.difference : cases.difference;
  // The stages of a workflow have no values between them.
  const hasRuns = isSweep && choices.groupings.some(({ key }) => key === "run");
  const hasYears = networks.length > 1 || haveYears(networks);
  const canSplit = metric.is_sum && ["bars", "table", "map"].includes(view);
  const group = isMap ? setup.place : setup.groupBy;
  const names = spans(snapshots).map(([name]) => name);
  const carriers = choices.groupings.find(({ key }) => key === "bus_carrier")?.values;
  const seconds = isMap && !difference ? secondsOf(metric, choices, setup.splitBy) : [];
  const second = seconds.find(({ key }) => key === setup.second)?.key ?? null;
  const relations = (Object.keys(RELATIVE) as Per[]).filter((key) => !second && fitsPer(metric, view, key) && (key !== "reference" || cases.difference !== null));
  const labelOf = (name: string) => carriers?.find(({ key }) => key === name)?.label || name || "No carrier";

  return (
    <div className="analysis-controls">
      <div className="analysis-filters">
        <label>
          Chart
          <select
            data-agent="show_statistics.chart"
            aria-label="Chart"
            value={view}
            onChange={(e) => change({ view: e.target.value as View })}
          >
            {(Object.keys(VIEWS) as View[]).filter((key) => (key !== "runs" || hasRuns) && (key !== "years" || hasYears || view === key)).map((key) => (
              <option
                key={key}
                value={key}
                disabled={!fitsView(metric, key)}
              >
                {key === "runs" && batch ? `Over ${batch.title}` : VIEWS[key]}
              </option>
            ))}
          </select>
        </label>
        <label>
          {isMap ? "Place" : "By"}
          <select
            data-agent="show_statistics.group_by"
            aria-label="Group by"
            value={group}
            onChange={(e) =>
              change(
                isMap
                  ? { place: e.target.value }
                  : // What was split without a choice stays so.
                    {
                      groupBy: e.target.value,
                      part: null,
                      ...(chosen.splitBy === null && setup.splitBy !== null ? { splitBy: setup.splitBy, splitOf: metric.key } : {}),
                    },
              )
            }
          >
            {view === "years" && <option value={PATHWAY}>Pathway</option>}
            {options.map(({ key, label }) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {setup.carriers.length > 1 && (
          <label>
            Energy carrier
            <select
              data-agent="show_statistics.where"
              aria-label="Energy carrier"
              title="Each has a scale of its own, so the map shows one at a time"
              value={setup.where.bus_carrier![0]}
              onChange={(e) => change({ carrier: e.target.value })}
            >
              {setup.carriers.map((name) => (
                <option key={name} value={name}>
                  {labelOf(name)}
                </option>
              ))}
            </select>
          </label>
        )}
        {canSplit && (
          <label>
            Split by
            <select
              data-agent="show_statistics.split_by"
              aria-label="Split by"
              value={setup.splitBy ?? ""}
              onChange={(e) =>
                change({
                  splitBy: e.target.value || null,
                  splitOf: null,
                  // Without any choice, it would be split again.
                  ...(metric.split_by && !isMap ? { groupBy: group } : {}),
                })
              }
            >
              {!isMap && <option value="">Nothing</option>}
              {groupingsOf(metric, choices)
                .filter(({ key, is_case }) => key !== group && !is_case)
                .map(({ key, label }) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
            </select>
          </label>
        )}
        {subtracted.length > 0 && (
          <label>
            Compare
            <select
              data-agent="show_cases.difference"
              aria-label="Compare"
              value={difference ?? ""}
              onChange={(e) => void act("show_cases", { difference: (e.target.value || null) as ShownCases["difference"] })}
            >
              <option value="">values</option>
              {subtracted.map(({ key, name }) => (
                <option key={key} value={key}>
                  difference to {name}
                </option>
              ))}
            </select>
          </label>
        )}
        {isMap && !INPUT_METRICS.includes(metric.key) && (
          <label>
            Lines
            <select data-agent="show_statistics.lines" aria-label="Lines" value={setup.lines ?? ""} onChange={(e) => change({ lines: (e.target.value || null) as LineValue | null })}>
              <option value="">only the grid</option>
              {Object.entries(LINES).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        )}
        {isMap && setup.lines && (
          <label>
            Lines by
            <select data-agent="show_statistics.lines_by" aria-label="Lines by" value={setup.linesBy ?? LINES_BY} onChange={(e) => change({ linesBy: e.target.value })}>
              {lineGroups(choices).map(({ key, label }) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        )}
        {seconds.length > 0 && (
          <label title="In the lower half of each circle, with a scale of its own">
            Below it
            <select data-agent="show_statistics.second" aria-label="Second statistic" value={second ?? ""} onChange={(e) => change({ second: (e.target.value || null) as Metric | null })}>
              <option value="">nothing</option>
              {seconds.map(({ key, label }) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        )}
        {relations.length > 0 && (
          <label>
            Relative to
            <select data-agent="show_statistics.per" aria-label="Relative to" value={relations.includes(setup.per!) ? setup.per! : ""} onChange={(e) => change({ per: (e.target.value || null) as Per | null })}>
              <option value="">nothing</option>
              {relations.map((key) => (
                <option key={key} value={key}>
                  {RELATIVE[key]}
                </option>
              ))}
            </select>
          </label>
        )}
        {!["time", "duration", "days"].includes(view) && group !== PATHWAY && (metric.is_sum || !isMap) && (
          <label title="The others are summed up">
            Show
            <select data-agent="show_statistics.most" aria-label="How many" value={setup.most ?? ""} onChange={(e) => change({ most: Number(e.target.value) || null })}>
              <option value="">the largest</option>
              {[...new Set([...MOST, ...(setup.most ? [setup.most] : [])])].sort((a, b) => a - b).map((count) => (
                <option key={count} value={count}>
                  the largest {count}
                </option>
              ))}
            </select>
          </label>
        )}
        <Filter choices={choices} setup={setup} />
        {view !== "days" && ["time", "duration"].includes(view) && names.length > 0 && (
          <label>
            Show
            <select
              data-agent="show_statistics.span"
              aria-label="Time span"
              value={span}
              onChange={(e) => change({ span: e.target.value as Span })}
            >
              {["All", ...names].map((name) => (
                <option key={name} value={name}>
                  {name === "All" ? "the whole period" : `one ${name.toLowerCase()}`}
                </option>
              ))}
            </select>
          </label>
        )}
        <AddToReport
          block={{
            kind: "chart",
            metric: metric.key,
            chart: view,
            group_by: group,
            split_by: canSplit && setup.splitBy !== group ? setup.splitBy : null,
            where: setup.where,
            per: relations.includes(setup.per!) ? setup.per : null,
            most: setup.most,
            lines: setup.lines,
            lines_by: setup.linesBy,
            second,
            components: only,
            cases: forReport(cases, view),
            in_groups: inGroups,
            part: view === "days" ? partOf(chosen, only) : null,
          }}
        />
      </div>
    </div>
  );
}

export interface ChartFilter {
  where: Resolved["where"];
  components: Shown[] | null;
  in_groups: GroupRef[] | null;
}

function Comparison(props: {
  setup: Resolved;
  filter: ChartFilter;
  cases: ShownCases;
  pickBy: (groupBy: string, splitBy: string | null, metric?: Metric) => OnPick;
  isFixed: boolean;
  /** Not of what is kept, which can be of another network. */
  withLines: boolean;
  onTip: OnTip;
  onEmpty: (isEmpty: boolean) => void;
}) {
  const { setup, filter, cases, pickBy, isFixed, withLines, onTip, onEmpty } = props;
  const [focus, setFocus] = useState<string | null>(null);
  const marks = useMarks();
  const isMap = setup.view === "map";
  const question = { ...questionOf(setup, filter.components, cases), in_groups: filter.in_groups };
  const { group_by: groupBy, split_by: splitBy } = question;
  const { data, isCurrent } = useResult("get_analysis", question);
  useEmpty(data && isCurrent ? data.groups.length === 0 && !data.second?.groups.length : false, onEmpty);
  if (!data) return null;
  // While the next answer is on its way, the old one must not look like it.
  const isWaiting = !isCurrent;
  const isSplit = splitBy !== null && data.metric === setup.metric.key;
  const second = (isMap && data.second) || null;
  const lineKinds = (isMap && data.map_lines?.kinds) || [];
  /** Otherwise, the scale below the map has the only colour. */
  const hasLineKey = lineKinds.length > (setup.linesBy ? 0 : 1);
  const onPick = pickBy(groupBy, splitBy);
  const isMarked: IsMarked = (group, part) => isAmong(marks, [[groupBy, group], [splitBy, part]]);
  const isEmpty = data.groups.length === 0 && !second?.groups.length;
  const isComparing = data.cases.length > 1;
  const { factor, unit } = scaleOf(data.totals.map(number), data);
  const sums = data.parts.map((_, i) =>
    data.groups.reduce((sum, { values }) => sum + (number(values[i]) ?? 0), 0),
  );
  const scale = scaleOf(sums, data);
  const isSided = hasSides(data.parts);
  /** Bars to both sides need the whole width, so their key is below, too. */
  const isBars = isSplit && setup.view === "bars";
  // In a report, a tall key beside a few bars would leave most of the figure empty.
  const isTall = isFixed && data.parts.length > data.groups.length + 2;
  const isBelow = isBars && (isSided || isTall);
  // Supply and demand cancel out, so their sum says nothing.
  const hasTotal = !isEmpty && !second && data.totals.some((total) => total !== null) && !["energy_balance", "net_balance", "revenue"].includes(data.metric);

  return (
    <div className="analysis-chart" data-waiting={isWaiting}>
      <header>
        <h2>{data.label}{second && ` and ${second.label.toLowerCase()}`}</h2>
        <RelativeTo name={data.relative_to} />
        {hasTotal && data.cases.length <= MOST_TOTALS && (
          <span className="muted">
            {data.is_sum ? "Total" : "Mean"}{" "}
            {isComparing
              ? data.cases.map((name, i) => `${name}: ${show(number(data.totals[i]), factor)}`).join(" · ")
              : show(number(data.total), factor)}{" "}
            {unit}
          </span>
        )}
        {second && (
          <span className="muted">
            Above: {data.label.toLowerCase()}. Below: {second.label.toLowerCase()}
          </span>
        )}
        {isSided && setup.view === "bars" && (
          <span className="muted">
            {data.relative_to === null
              ? "Supply to the right, withdrawal to the left"
              : "To the right: more supply or less withdrawal. To the left: less supply or more withdrawal"}
          </span>
        )}
        {setup.metric.note && <span className="muted">({setup.metric.note})</span>}
        {isComparing && !isEmpty && data.relative_to === null && data.groups.some((group) => group.case !== "") && isSame(data.groups) && (
          <span className="muted">The same in all cases</span>
        )}
        <Notes notes={[...new Set([...data.notes, ...(second?.notes ?? [])])]} />
        <OtherUnits units={data.other_units} areLimits={data.metric === LIMIT_PRICE} />
        {second && <OtherUnits units={second.other_units.filter((unit) => !data.other_units.includes(unit))} />}
        <AddedUp data={second && second.energy_carriers.length > data.energy_carriers.length ? second : data} by={[groupBy, splitBy]} />
        {data.left_out > 0 && !isMap && (
          <span className="muted">“Other” sums up the {data.left_out} smallest groups</span>
        )}
      </header>
      {isEmpty && !isMap ? (
        <p className="muted">
          {NEEDS_EXPANSION.includes(data.metric)
            ? "No generator, link or process here can expand. Filter by component type to see lines and transformers. Stores are not in this chart."
            : data.relative_to !== null
              ? "No difference."
              : !filter.components && NOTHING}
          {NOT_OF_STORES.includes(data.metric) && !NEEDS_EXPANSION.includes(data.metric) && " Stores have a storage capacity instead."}
        </p>
      ) : (
        <div className="analysis-body" data-below={isBelow}>
          {isMap ? (
            <Suspense fallback={<div />}>
              <PieMap
                data={data}
                withLines={withLines && groupBy === "bus"}
                isFixed={isFixed}
                focus={focus}
                isMarked={isMarked}
                onPick={onPick}
                onPickSecond={pickBy(groupBy, splitBy, second?.metric)}
                onTip={onTip}
              />
            </Suspense>
          ) : setup.view === "table" ? (
            <AnalysisTable data={data} isSplit={isSplit} isWaiting={isWaiting} isMarked={isMarked} onPick={onPick} />
          ) : (
            <BarChart
              data={data}
              isSplit={isSplit}
              plain={COLOURED.includes(groupBy) ? null : ACCENT}
              focus={focus}
              isMarked={isMarked}
              onPick={onPick}
              onTip={onTip}
            />
          )}
          {isSplit && setup.view !== "table" && (
            <Key
              title={second ? `Above: ${data.label.toLowerCase()}` : isMap && splitBy === "carrier" ? "Technology" : "Split"}
              unit={isComparing ? "" : scale.unit}
              hint="Select its components"
              // The sum of several cases means nothing.
              entries={entriesOf(isComparing ? data.parts.map((part) => ({ ...part, side: null })) : data.parts, (_, i) =>
                isComparing ? "" : show(sums[i]!, scale.factor),
              )}
              marked={data.parts.map(({ key }) => key).filter((key) => isMarked(null, key))}
              onFocus={setFocus}
              onPick={(key, add) => onPick(null, key, add)}
            />
          )}
          {(second || hasLineKey) && (
            <div className="more-keys">
              {second && <SecondKey data={second} isMarked={isMarked} onFocus={setFocus} onPick={pickBy(groupBy, splitBy, second.metric)} />}
              {hasLineKey && (
                <ul className="line-key" aria-label="Lines">
                  {lineKinds.map(({ key, label, color }) => (
                    <li key={key}>
                      <i style={{ background: visible(color) }} /> {label}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** The parts of the lower halves of the circles. */
function SecondKey({ data, isMarked, onFocus, onPick }: { data: Answer; isMarked: IsMarked; onFocus: (key: string | null) => void; onPick: OnPick }) {
  const sums = data.parts.map((_, i) => data.groups.reduce((sum, { values }) => sum + (number(values[i]) ?? 0), 0));
  const { factor, unit } = scaleOf(sums, data);
  return (
    <Key
      title={`Below: ${data.label.toLowerCase()}`}
      unit={unit}
      hint="Select its components"
      entries={entriesOf(data.parts, (_, i) => show(sums[i]!, factor))}
      marked={data.parts.map(({ key }) => key).filter((key) => isMarked(null, key))}
      onFocus={onFocus}
      onPick={(key, add) => onPick(null, key, add)}
    />
  );
}
