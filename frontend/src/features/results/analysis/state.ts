import { create } from "zustand";
import type { Actions, AnalysisChoices, Ref, ShowStatisticsArgs } from "../../../core/generated";
import type { Span } from "../DispatchPanel";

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
  groupBy: string;
  splitBy: string | null;
  /** Where the map puts its symbols. */
  place: string;
  /** One kind of bus, null for all, or undefined for what suits the metric. */
  busCarrier: string | null | undefined;
  where: Where;
  only: Ref[] | null;
  span: Span;
  /** The part that the day pattern shows. */
  part: string | null;
}

const START: Setup = {
  network: null,
  metric: "energy_balance",
  view: "bars",
  groupBy: "carrier",
  splitBy: null,
  place: "bus",
  busCarrier: undefined,
  where: {},
  only: null,
  span: "All",
  part: null,
};

export const useSetup = create<Setup>(() => START);
export const change = (changes: Partial<Setup>) => useSetup.setState(changes);
export const restart = (network: number) => useSetup.setState({ ...START, network });

/** What the agent wants to show, instead of all that was chosen before. */
export function follow(network: number, request: ShowStatisticsArgs): Setup {
  const setup: Setup = {
    ...START,
    network,
    metric: request.metric,
    view: request.chart ?? "bars",
    ...(request.chart === "map"
      ? { place: request.group_by ?? "bus" }
      : { groupBy: request.group_by ?? "carrier" }),
    splitBy: request.split_by ?? null,
    busCarrier: request.bus_carrier === "*" ? null : (request.bus_carrier ?? undefined),
    where: request.where ?? {},
    only: request.components ?? null,
    span: request.span ?? "All",
    part: request.part ?? null,
  };
  useSetup.setState(setup);
  return setup;
}

/** Energy of different kinds, such as power and heat, does not add up to anything. */
const OF_ONE_KIND: Metric[] = ["energy_balance", "supply", "withdrawal", "curtailment"];

/** The choices that fit the network, which may have changed since they were made. */
export function resolve(setup: Setup, choices: AnalysisChoices) {
  const metric = choices.metrics.find(({ key }) => key === setup.metric)!;
  const grouping = (key: string | null) => choices.groupings.find((g) => g.key === key);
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
    groupBy: grouping(setup.groupBy) ? setup.groupBy : "carrier",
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
export function questionOf(setup: Resolved, only: Ref[] | null) {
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
