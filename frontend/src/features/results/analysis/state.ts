import { createContext, useContext } from "react";
import { create, useStore } from "zustand";
import type { Actions, AnalysisChoices, Item, Shown, ShownCases, ShowStatisticsArgs } from "../../../core/generated";
import { busesOf } from "../../../core/look";
import { useSource, type Source } from "../source";
import type { Span } from "../spans";
import { usualGroups } from "./usual";

type MetricChoice = AnalysisChoices["metrics"][number];
export type Metric = MetricChoice["key"];
export const VIEWS = {
  bars: "Bars",
  runs: "Over the runs",
  time: "Over time",
  duration: "Duration",
  days: "Day pattern",
  map: "Map",
  table: "Table",
} as const;
export type View = keyof typeof VIEWS;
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

/** The choices that fit the network, which may have changed since they were made. */
export function resolve(setup: Setup, choices: AnalysisChoices, only: Shown[] | null) {
  const metric = choices.metrics.find(({ key }) => key === setup.metric)!;
  const grouping = (key: string | null | undefined) =>
    groupingsOf(metric, choices).find((g) => g.key === key);
  const where: Where = {};
  for (const [key, values] of Object.entries(setup.where)) {
    // Also a statistic that cannot be grouped by composites can show only some of them.
    const known = new Set(choices.groupings.find((g) => g.key === key)?.values.map((value) => value.key));
    const left = values.filter((value) => known.has(value));
    if (left.length > 0) where[key] = left;
  }
  const filters = Object.values(where).reduce((sum, values) => sum + values.length, 0);
  const needsTime = ["time", "duration", "days"].includes(setup.view);
  const isMissing = (needsTime && !metric.over_time) || (setup.view === "runs" && !grouping("run"));
  const view = isMissing ? ("bars" as const) : setup.view;
  const chosen = grouping(setup.groupBy);
  const by = chosen && !(chosen.is_case && ["days", "runs"].includes(view)) ? chosen.key : null;
  const split = grouping(setup.splitBy);
  const usual = usualGroups(metric, view, by, metric.is_sum && split && !split.is_case ? split.key : null, comparesComposites(metric, choices, only));
  return {
    metric,
    view,
    // A day pattern shows a part of one case, and the runs are on the axis already.
    groupBy: usual.groupBy,
    splitBy: usual.splitBy === usual.groupBy ? null : usual.splitBy,
    place: grouping(setup.place)?.is_place ? setup.place : "bus",
    where,
    filters: filters - (where.bus_carrier?.length ?? 0),
    /** Those that a map can choose from, if it shows one at a time. */
    carriers: [] as string[],
  };
}

/** Means of different energy carriers, such as the prices of power and hydrogen, share no scale. */
export const isApart = (setup: Resolved) => setup.view === "map" && !setup.metric.is_sum;

/** Other charts show an energy carrier that is selected. A filter for it would be out of sight there. */
export function onAllCarriers(setup: Resolved): Resolved {
  const { bus_carrier: _, ...where } = setup.where;
  return { ...setup, where, carriers: [] };
}

/**
 * A map of means shows one energy carrier at a time, at first that with the most buses.
 * `known` has those with a value, once the server has said so.
 */
export function onOneCarrier(setup: Resolved, only: Shown[] | null, items: Item[], known: string[]): Resolved {
  if (!isApart(setup)) return onAllCarriers(setup);
  const buses = only && new Set(busesOf(items, only));
  const counts = new Map<string, number>();
  for (const { type, name, values } of items) {
    const carrier = String(values.carrier ?? "AC");
    if (type === "Bus" && (!buses || buses.has(name))) counts.set(carrier, (counts.get(carrier) ?? 0) + 1);
  }
  const all = [...counts].sort((a, b) => b[1] - a[1]).map(([carrier]) => carrier);
  const wanted = setup.where.bus_carrier ?? [];
  // One that was asked for by name stays, also if it has no value.
  const found = known.length > 0 ? all.filter((carrier) => known.includes(carrier) || wanted.includes(carrier)) : [];
  const carriers = found.length > 0 ? found : all;
  if (carriers.length < 2) return onAllCarriers(setup);
  const shown = carriers.find((carrier) => wanted.includes(carrier)) ?? carriers[0]!;
  return { ...setup, where: { ...setup.where, bus_carrier: [shown] }, carriers };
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
  const onMap = setup.metric.is_sum ? "carrier" : null;
  return {
    metric: setup.metric.key,
    group_by: groupBy,
    split_by: isMap ? onMap : setup.splitBy === groupBy ? null : setup.splitBy,
    limit: isMap || withAll ? ALL : setup.view === "table" ? MOST_ROWS : setup.view === "runs" ? MOST_LINES : MOST_BARS,
    where: setup.where,
    components: only,
    cases,
  };
}
