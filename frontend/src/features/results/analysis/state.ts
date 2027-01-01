import { createContext, useContext } from "react";
import { create, useStore } from "zustand";
import { INPUT_METRICS } from "../../../core/generated";
import type { Actions, AnalysisChoices, Item, Shown, ShownCases, ShowStatisticsArgs } from "../../../core/generated";
import { busesOf } from "../../../core/look";
import { useSource, type Source } from "../source";
import type { Span } from "../spans";
import { usualGroups } from "./usual";
import { PATHWAY } from "./years";

type MetricChoice = AnalysisChoices["metrics"][number];
export type Metric = MetricChoice["key"];
export const VIEWS = {
  bars: "Bars",
  runs: "Over the runs",
  years: "Over the years",
  time: "Over time",
  duration: "Duration",
  days: "Day pattern",
  map: "Map",
  sankey: "Sankey diagram",
  table: "Table",
} as const;
export type View = keyof typeof VIEWS;
/** A filter with this before its name has what is left out, see `picking.py`. */
export const EXCEPT = "not ";
export type Per = NonNullable<ShowStatisticsArgs["per"]>;
/** What values can be shown in relation to. */
export const RELATIVE: Record<Per, string> = {
  total: "the total, in %",
  reference: "the reference, in %",
  demand: "the demand",
};
export type LineValue = NonNullable<ShowStatisticsArgs["lines"]>;
export const LINES: Record<LineValue, string> = { flow: "net flow", capacity: "capacity" };
/** How many groups or parts stay before the rest is summed up. */
export const MOST = [3, 5, 8, 12, 20, 30];
export type Where = NonNullable<Actions["get_analysis"]["arguments"]["where"]>;

/** What the user has chosen. It outlives the view, which closes with its tab. */
export interface Setup {
  /** The network that it was chosen for. */
  network: number | null;
  metric: Metric;
  view: View;
  /** Undefined for what suits the metric. */
  groupBy: string | undefined;
  splitBy: string | null;
  /** The metric that is split like this by itself. Others do not take it over. */
  splitOf: Metric | null;
  /** Where the map puts its symbols. */
  place: string;
  where: Where;
  /** The energy carrier that was picked on a map with one at a time. Other charts do not take it over. */
  carrier: string | null;
  per: Per | null;
  most: number | null;
  /** What the lines of a map show. */
  lines: LineValue | null;
  /** What the colours of the lines stand for. Null for the energy carrier. */
  linesBy: string | null;
  /** Another statistic on the same map, in the lower half of each circle. */
  second: Metric | null;
  span: Span;
  /** The part that the day pattern shows, and the components of which it is a part. */
  part: { key: string; of: Shown[] | null } | null;
  /** The snapshot around which charts of the inputs show a span. Results share a moment. */
  at: number;
}

const START: Setup = {
  network: null,
  metric: "energy_balance",
  view: "bars",
  groupBy: undefined,
  splitBy: null,
  splitOf: null,
  place: "bus",
  where: {},
  carrier: null,
  per: null,
  most: null,
  lines: null,
  linesBy: null,
  second: null,
  span: "All",
  part: null,
  at: 0,
};

/** Inputs and results have a tab each, and each keeps its own choices. */
const FIRST: Record<Source, Setup> = {
  results: START,
  inputs: { ...START, metric: "installed_capacity" },
};
const SETUPS = {
  results: create<Setup>(() => FIRST.results),
  inputs: create<Setup>(() => FIRST.inputs),
};

/** For a chart outside of the tabs, which has its own choices. */
export const SetupContext = createContext<(typeof SETUPS)[Source] | null>(null);
/** The choices of a chart that the agent, the user or a report describes. */
export const storeOf = (setup: Setup) => create<Setup>(() => setup);
const useOwn = () => {
  const tab = SETUPS[useSource()];
  return useContext(SetupContext) ?? tab;
};

export function useSetup(): Setup;
export function useSetup<T>(read: (setup: Setup) => T): T;
export function useSetup<T>(read?: (setup: Setup) => T) {
  return useStore(useOwn(), read ?? ((setup) => setup as T));
}
/** Changes the choices of the tab that asks for it. */
export const useChange = () => useOwn().setState as (changes: Partial<Setup>) => void;
/** Another network starts anew, unless the user only goes from one open network to the next. */
export const restart = (source: Source, network: number, isOpen: (network: number) => boolean) => {
  const before = SETUPS[source].getState();
  const isNext = before.network !== null && isOpen(before.network);
  SETUPS[source].setState({ ...(isNext ? { ...before, part: null } : FIRST[source]), network });
};

/** The chosen part, unless it was a part of something else. */
export const partOf = ({ part }: Setup, only: Shown[] | null) =>
  part && JSON.stringify(part.of) === JSON.stringify(only) ? part.key : null;

/** What the agent wants to show, instead of all that was chosen before. */
export function follow(
  source: Source,
  network: number,
  request: ShowStatisticsArgs,
  shown: Shown[] | null,
): Setup {
  const setup = setupOf(network, request, shown);
  SETUPS[source].setState(setup);
  return setup;
}

/** The choices that belong to these arguments of `show_statistics`. */
export function setupOf(network: number, request: ShowStatisticsArgs, shown: Shown[] | null): Setup {
  return {
    ...START,
    network,
    metric: request.metric,
    view: request.chart ?? "bars",
    ...(request.chart === "map"
      ? { place: request.group_by ?? "bus" }
      : { groupBy: request.group_by ?? undefined }),
    splitBy: request.split_by ?? null,
    where: request.where ?? {},
    per: request.per ?? null,
    most: request.most ?? null,
    lines: request.lines ?? null,
    linesBy: request.lines_by ?? null,
    second: request.second ?? null,
    span: request.span ?? "All",
    part: request.part ? { key: request.part, of: shown } : null,
    at: request.snapshot ?? 0,
  };
}

/** A composite has no capacity of its own, only energy and money that it exchanges. */
export const groupingsOf = (metric: MetricChoice, choices: AnalysisChoices) =>
  choices.groupings.filter(({ key }) => !["composite", "composite_type"].includes(key) || metric.by_composite);

/** Several composites are compared with each other, if the results know any. */
export const comparesComposites = (metric: MetricChoice, choices: AnalysisChoices, only: Shown[] | null) =>
  only !== null &&
  only.length > 1 &&
  only.every(({ type }) => type === "Composite") &&
  groupingsOf(metric, choices).some(({ key }) => key === "composite");

/** The group that a filter is about. */
export const nameOf = (key: string) => (key.startsWith(EXCEPT) ? key.slice(EXCEPT.length) : key);
/** These have the cases on an axis already, or room for one only. */
export const NO_CASES: View[] = ["days", "runs", "years", "sankey"];
type Grouping = AnalysisChoices["groupings"][number];
/** What a chart can be grouped by. The energy carriers are in a Sankey diagram already. */
export const canGroup = (view: View, { key, is_case, is_place }: Grouping) =>
  view === "map" ? is_place : view === "sankey" ? !is_case && !is_place && key !== "bus_carrier" : !(is_case && NO_CASES.includes(view));
/** The statistic that a Sankey diagram shows. */
const OF_FLOWS: Metric = "energy_balance";
const NEEDS_TIME: View[] = ["time", "duration", "days"];
/** The only statistic of limits, which are at no bus. */
export const LIMIT_PRICE = "limit_price";
/** Whether a chart can show these values. */
export const fitsView = ({ key, over_time }: MetricChoice, view: View) =>
  (over_time || !NEEDS_TIME.includes(view)) && !(key === LIMIT_PRICE && view === "map") && (view !== "sankey" || key === OF_FLOWS);
/** Whether these values can be shown in relation to something. */
export const fitsPer = (metric: MetricChoice, view: View, per: Per) =>
  view !== "sankey" && !NEEDS_TIME.includes(view) && (metric.relations ?? []).includes(per);

/** These give and take, so a circle has a half for each. */
const TWO_SIDED: Metric[] = ["energy_balance", "net_balance", "revenue"];
const isOfComposites = (key: string | null) => key === "composite" || key === "composite_type";
const fitsHalf = ({ key, is_sum }: MetricChoice) => is_sum && !TWO_SIDED.includes(key);
/** What a map can show in the lower half of its circles, beside a statistic in the upper one. */
export const secondsOf = (metric: MetricChoice, { metrics }: AnalysisChoices, splitBy: string | null) =>
  fitsHalf(metric) ? metrics.filter((one) => one.key !== metric.key && fitsHalf(one) && (one.by_composite || !isOfComposites(splitBy))) : [];
/** What the lines of a map can have colours for. Others have too many values. */
export const lineGroups = ({ groupings }: AnalysisChoices) =>
  groupings.filter(({ key, is_case }) => !is_case && !["bus", "name", "composite"].includes(key));
export const LINES_BY = "bus_carrier";

/** The choices that fit the network, which may have changed since they were made. */
export function resolve(setup: Setup, choices: AnalysisChoices, only: Shown[] | null) {
  const metric = choices.metrics.find(({ key }) => key === setup.metric)!;
  const grouping = (key: string | null | undefined) =>
    groupingsOf(metric, choices).find((g) => g.key === key);
  const where: Where = {};
  for (const [key, values] of Object.entries(setup.where)) {
    // Also a statistic that cannot be grouped by composites can show only some of them.
    const known = new Set(choices.groupings.find((g) => g.key === nameOf(key))?.values.map((value) => value.key));
    const left = values.filter((value) => known.has(value));
    if (left.length > 0) where[key] = left;
  }
  const filters = Object.values(where).reduce((sum, values) => sum + values.length, 0);
  const isMissing = !fitsView(metric, setup.view) || (setup.view === "runs" && !grouping("run"));
  const view = isMissing ? ("bars" as const) : setup.view;
  const chosen = grouping(setup.groupBy);
  const isByPathway = view === "years" && setup.groupBy === PATHWAY;
  const by = isByPathway ? PATHWAY : chosen && canGroup(view === "map" ? "bars" : view, chosen) ? chosen.key : null;
  const split = grouping(setup.splitBy);
  const splitBy = metric.is_sum && split && !split.is_case ? split.key : null;
  const usual = usualGroups(metric, view, by, splitBy, comparesComposites(metric, choices, only));
  const place = grouping(setup.place)?.is_place ? setup.place : "bus";
  const onMap = metric.is_sum ? (splitBy !== place && splitBy) || "carrier" : null;
  // Only results have them.
  const lines = view === "map" && !INPUT_METRICS.includes(metric.key) ? setup.lines : null;
  return {
    metric,
    view,
    // A day pattern shows a part of one case, and the runs are on the axis already.
    groupBy: usual.groupBy,
    splitBy: view === "map" ? onMap : usual.splitBy === usual.groupBy ? null : usual.splitBy,
    place,
    where,
    filters,
    carrier: setup.carrier,
    per: setup.per && fitsPer(metric, view, setup.per) ? setup.per : null,
    most: NEEDS_TIME.includes(view) ? null : setup.most,
    lines,
    linesBy: lines && lineGroups(choices).some(({ key }) => key === setup.linesBy) ? setup.linesBy : null,
    second: view === "map" && secondsOf(metric, choices, onMap).some(({ key }) => key === setup.second) ? setup.second : null,
    /** Those that a map can choose from, if it shows one at a time. */
    carriers: [] as string[],
  };
}

/** Means of different energy carriers, such as the prices of power and hydrogen, share no scale. */
export const isApart = (setup: Resolved) => setup.view === "map" && !setup.metric.is_sum;

/**
 * A map of means shows one energy carrier at a time, at first that with the most buses.
 * `known` has those with a value, once the server has said so.
 */
export function onOneCarrier(setup: Resolved, only: Shown[] | null, items: Item[], known: string[]): Resolved {
  if (!isApart(setup)) return setup;
  const buses = only && new Set(busesOf(items, only));
  const counts = new Map<string, number>();
  for (const { type, name, values } of items) {
    const carrier = String(values.carrier ?? "AC");
    if (type === "Bus" && (!buses || buses.has(name))) counts.set(carrier, (counts.get(carrier) ?? 0) + 1);
  }
  const all = [...counts].sort((a, b) => b[1] - a[1]).map(([carrier]) => carrier);
  const wanted = setup.carrier ? [setup.carrier] : (setup.where.bus_carrier ?? []);
  // One that was asked for by name stays, also if it has no value.
  const found = known.length > 0 ? all.filter((carrier) => known.includes(carrier) || wanted.includes(carrier)) : [];
  const carriers = found.length > 0 ? found : all;
  const isAlone = new Set(items.filter(({ type }) => type === "Bus").map(({ values }) => String(values.carrier ?? "AC"))).size < 2;
  if (isAlone || carriers.length === 0) return setup;
  const shown = carriers.find((carrier) => wanted.includes(carrier)) ?? carriers[0]!;
  const { [`${EXCEPT}bus_carrier`]: _, ...where } = setup.where;
  // It has a choice of its own, so it is no filter.
  return { ...setup, where: { ...where, bus_carrier: [shown] }, carriers, filters: setup.filters - (setup.where.bus_carrier?.length ?? 0) };
}
export type Resolved = ReturnType<typeof resolve>;

const MOST_BARS = 25;
/** More lines are hard to tell apart. */
const MOST_LINES = 12;
const MOST_ROWS = 500;
/** Every place is on the map. */
const ALL = 1_000_000;

/** What bars, a map or a table ask the server for. */
export function questionOf(setup: Resolved, only: Shown[] | null, cases: ShownCases, withAll = false) {
  const isMap = setup.view === "map";
  const groupBy = isMap ? setup.place : setup.groupBy;
  const isOverYears = setup.view === "years";
  const splitBy = setup.splitBy === groupBy || isOverYears ? null : setup.splitBy;
  // A half of a circle has no room for less than nothing.
  const second = isMap && !cases.difference ? setup.second : null;
  // Of a split, the parts are those that a chart can have too many of. `keep` in `charts.py` does the same.
  const isSplit = splitBy !== null && setup.view !== "runs";
  // The rest is one more.
  const { most } = setup;
  return {
    metric: setup.metric.key,
    group_by: groupBy,
    split_by: splitBy,
    limit: isMap || withAll ? ALL : most && !isSplit ? most + 1 : setup.view === "table" ? MOST_ROWS : setup.view === "runs" || isOverYears ? MOST_LINES : MOST_BARS,
    ...(most && isSplit ? { most_parts: most } : {}),
    where: setup.where,
    // Without a difference there is no reference.
    per: second || (setup.per === "reference" && !cases.difference) ? null : setup.per,
    lines: setup.lines,
    lines_by: setup.linesBy,
    second,
    ...(isOverYears ? { over_years: true } : {}),
    components: only,
    cases,
  };
}
