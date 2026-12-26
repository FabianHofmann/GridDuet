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

export function useSetup(): Setup;
export function useSetup<T>(read: (setup: Setup) => T): T;
export function useSetup<T>(read?: (setup: Setup) => T) {
  return useStore(SETUPS[useSource()], read ?? ((setup) => setup as T));
}
/** Changes the choices of the tab that asks for it. */
export const useChange = () => SETUPS[useSource()].setState as (changes: Partial<Setup>) => void;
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
  const setup: Setup = {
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
  SETUPS[source].setState(setup);
  return setup;
}

/** A composite has no capacity of its own, only energy and money that it exchanges. */
export const groupingsOf = (metric: AnalysisChoices["metrics"][number], choices: AnalysisChoices) =>
  choices.groupings.filter(({ key }) => key !== "composite" || metric.by_composite);

/** The choices that fit the network, which may have changed since they were made. */
export function resolve(setup: Setup, choices: AnalysisChoices) {
  const metric = choices.metrics.find(({ key }) => key === setup.metric)!;
  const grouping = (key: string | null | undefined) =>
    groupingsOf(metric, choices).find((g) => g.key === key);
  const where: Where = {};
  for (const [key, values] of Object.entries(setup.where)) {
    const known = new Set(grouping(key)?.values.map((value) => value.key));
    const left = values.filter((value) => known.has(value));
    if (left.length > 0) where[key] = left;
  }
  const filters = Object.values(where).reduce((sum, values) => sum + values.length, 0);
  const needsTime = ["time", "duration", "days"].includes(setup.view);
  return {
    metric,
    view: needsTime && !metric.over_time ? ("bars" as const) : setup.view,
    groupBy: grouping(setup.groupBy)?.key ?? metric.group_by,
    splitBy: metric.is_sum && grouping(setup.splitBy) ? setup.splitBy : null,
    place: grouping(setup.place)?.is_place ? setup.place : "bus",
    where,
    filters,
  };
}
export type Resolved = ReturnType<typeof resolve>;

const ENERGY: Metric[] = [
  "energy_balance",
  "supply",
  "withdrawal",
  "curtailment",
  "demand",
  "available_energy",
];

/** Tells if a chart of the whole network adds up different energies, such as power and heat. */
export function isMixed({ metric, view, groupBy, splitBy }: Resolved, choices: AnalysisChoices) {
  const kinds = choices.groupings.find(({ key }) => key === "bus_carrier")!.values;
  const canSplit = view === "bars" || view === "table";
  const isApart = view !== "map" && (groupBy === "bus_carrier" || (canSplit && splitBy === "bus_carrier"));
  return kinds.length > 1 && ENERGY.includes(metric.key) && !isApart;
}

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
