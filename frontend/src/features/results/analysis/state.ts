import { createContext, useContext } from "react";
import { create, useStore } from "zustand";
import type { Actions, AnalysisChoices, Shown, ShowStatisticsArgs } from "../../../core/generated";
import { useSource, type Source } from "../source";
import type { Span } from "../spans";

export type Metric = AnalysisChoices["metrics"][number]["key"];
export const VIEWS = {
  bars: "Bars",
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
  /** Where the map puts its symbols. */
  place: string;
  /** One kind of bus, null for all, or undefined for what suits the metric. */
  busCarrier: string | null | undefined;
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
  place: "bus",
  busCarrier: undefined,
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
export const restart = (source: Source, network: number) =>
  SETUPS[source].setState({ ...FIRST[source], network });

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
    busCarrier: request.bus_carrier === "*" ? null : (request.bus_carrier ?? undefined),
    where: request.where ?? {},
    span: request.span ?? "All",
    part: request.part ? { key: request.part, of: shown } : null,
    at: request.snapshot ?? 0,
  };
}

/** Energy of different kinds, such as power and heat, does not add up to anything. */
const OF_ONE_KIND: Metric[] = [
  "energy_balance",
  "supply",
  "withdrawal",
  "curtailment",
  "demand",
  "available_energy",
];

/** A composite has no capacity of its own, only energy and money that it exchanges. */
export const groupingsOf = (metric: AnalysisChoices["metrics"][number], choices: AnalysisChoices) =>
  choices.groupings.filter(({ key }) => key !== "composite" || metric.by_composite);

/** The choices that fit the network, which may have changed since they were made. */
export function resolve(setup: Setup, choices: AnalysisChoices) {
  const metric = choices.metrics.find(({ key }) => key === setup.metric)!;
  const grouping = (key: string | null | undefined) =>
    groupingsOf(metric, choices).find((g) => g.key === key);
  const kinds = grouping("bus_carrier")?.values.map(({ key }) => key) ?? [];
  const suitable =
    kinds.length > 1 && OF_ONE_KIND.includes(setup.metric) ? choices.main_bus_carrier : null;
  const busCarrier =
    setup.busCarrier === undefined || (setup.busCarrier && !kinds.includes(setup.busCarrier))
      ? suitable
      : setup.busCarrier;
  const where: Where = {};
  for (const [key, values] of Object.entries(setup.where)) {
    const known = new Set(grouping(key)?.values.map((value) => value.key));
    const left = values.filter((value) => known.has(value));
    if (left.length > 0) where[key] = left;
  }
  const filters = Object.values(where).reduce((sum, values) => sum + values.length, 0);
  if (busCarrier !== null) where.bus_carrier = [busCarrier];
  const needsTime = ["time", "duration", "days"].includes(setup.view);
  return {
    metric,
    view: needsTime && !metric.over_time ? ("bars" as const) : setup.view,
    groupBy: grouping(setup.groupBy)?.key ?? metric.group_by,
    splitBy: metric.is_sum && grouping(setup.splitBy) ? setup.splitBy : null,
    place: grouping(setup.place)?.is_place ? setup.place : "bus",
    busCarrier,
    where,
    filters,
  };
}
export type Resolved = ReturnType<typeof resolve>;

const MOST_BARS = 25;
const MOST_ROWS = 500;
/** Every place is on the map. */
const ALL = 1_000_000;

/** What bars, a map or a table ask the server for. */
export function questionOf(setup: Resolved, only: Shown[] | null) {
  const isMap = setup.view === "map";
  const groupBy = isMap ? setup.place : setup.groupBy;
  const onMap = setup.metric.is_sum ? "carrier" : null;
  return {
    metric: setup.metric.key,
    group_by: groupBy,
    split_by: isMap ? onMap : setup.splitBy === groupBy ? null : setup.splitBy,
    limit: isMap ? ALL : setup.view === "table" ? MOST_ROWS : MOST_BARS,
    where: setup.where,
    components: only,
  };
}
