import { countOf, runName, solvedRuns, type Batch } from "../../../core/cases";
import type { Analysis, AnalysisChoices, OpenNetwork, ShownCases } from "../../../core/generated";
import type { View } from "./state";

type MetricChoice = AnalysisChoices["metrics"][number];
const OVER_TIME: View[] = ["time", "duration", "days"];
/** These have room for one case only. */
const SINGLE: View[] = ["days", "map", "sankey", "runs"];

/** What a chart can show of the chosen cases, and what it must say about the others. */
export function casesOf(cases: ShownCases, view: View, metric: MetricChoice, networks: OpenNetwork[] = [], batch: Batch | null = null) {
  const isOverTime = OVER_TIME.includes(view);
  let next = cases;
  let note: string | null = null;
  if (cases.total && view !== "years" && (isOverTime || !metric.adds_up_over_periods)) {
    if (cases.periods.length === 0)
      return {
        cases,
        note: null,
        problem: isOverTime
          ? "The sum of all periods has no values over time. Choose a period on the left."
          : `${metric.label} does not add up over the periods. Choose a period on the left.`,
      };
    next = { ...next, total: false };
  }
  // It takes what has a year, and a difference has no line of its own.
  if (view === "years") return { cases: { ...next, total: false, difference: null, reference: null }, note: null, problem: null };
  const isOverRuns = view === "runs";
  // The axis has all of them, unless some were chosen.
  if (isOverRuns && next.runs.length < 2) {
    const all = solvedRuns(batch);
    next = { ...next, runs: [...next.runs, ...all.filter((run) => !next.runs.includes(run))] };
  }
  // The difference of two cases is one map.
  const isPair = view === "map" && Object.entries(countOf(next)).every(([key, count]) => (key === next.difference ? count === 2 : count < 2)) && next.difference !== null;
  if (!isPair && SINGLE.includes(view) && Object.entries(countOf(next)).some(([key, count]) => count > 1 && !(isOverRuns && key === "run"))) {
    const isSeveral = next.networks.length > 1;
    const { runs, difference } = next;
    next = {
      networks: next.networks.slice(0, 1),
      runs: isOverRuns ? runs : runs.slice(0, 1),
      scenarios: next.scenarios.slice(0, 1),
      expected: next.scenarios.length === 0 && next.expected,
      periods: next.periods.slice(0, 1),
      total: next.periods.length === 0 && next.total,
      difference: isOverRuns && difference === "run" ? difference : null,
      reference: null,
    };
    note = `This chart has room for one case and shows ${namesOf(isOverRuns ? { ...next, runs: [] } : next, isSeveral ? networks : []).join(", ")}`;
  }
  const left = countOf(next);
  if (next.difference && left[next.difference] < 2) next = { ...next, difference: null };
  return { cases: next, note, problem: null };
}

/** Anything else than the one case that all other views show. */
export const isCompared = (cases: ShownCases) =>
  cases.expected || cases.total || Object.values(countOf(cases)).some((count) => count > 1);

/** What is chosen, in words. `networks` are those to name. */
export const namesOf = (
  { networks: ids, runs, scenarios, expected, periods, total }: ShownCases,
  networks: OpenNetwork[] = [],
) => [
  ...networks.filter(({ id }) => ids.includes(id)).map(({ name }) => name),
  ...runs,
  ...scenarios,
  ...(expected ? ["the expected value"] : []),
  ...periods.map(String),
  ...(total ? ["all periods"] : []),
];

/** What the values can be subtracted from: the network of reference, the first run, scenario and the first period. */
export function references(cases: ShownCases, networks: OpenNetwork[] = [], batch: Batch | null = null) {
  const count = countOf(cases);
  const found: { key: NonNullable<ShownCases["difference"]>; name: string }[] = [];
  if (count.network > 1)
    found.push({ key: "network", name: networks.find(({ id }) => id === (cases.reference ?? cases.networks[0]))?.name ?? "the first network" });
  if (count.run > 1) found.push({ key: "run", name: runName(batch, cases.runs[0]!) });
  if (count.scenario > 1) found.push({ key: "scenario", name: cases.scenarios[0] ?? "Expected" });
  if (count.period > 1) found.push({ key: "period", name: String(cases.periods[0] ?? "All periods") });
  return found;
}

/** Whether each group has the same value in all cases, such as the capacities that a run has chosen. */
export function isSame(groups: Analysis["groups"]): boolean {
  const near = (a: unknown, b: unknown) =>
    a === b || (typeof a === "number" && typeof b === "number" && Math.abs(a - b) <= 1e-6 * Math.max(Math.abs(a), Math.abs(b)));
  return [...Map.groupBy(groups, ({ key }) => key).values()].every(([first, ...others]) =>
    others.every(({ total, values }) => near(total, first!.total) && values.every((value, i) => near(value, first!.values[i]))),
  );
}

/** Parts that belong to the same case, in the order of the cases. */
export function byCase<T extends { case: string }>(parts: T[]): [string, T[]][] {
  return [...Map.groupBy(parts, (part) => part.case)];
}

/** What a chart in a report compares, or null for what all views show. Only one of several networks or runs is left out. */
export function forReport(chosen: ShownCases, view: View): ShownCases | null {
  const cases = view === "years" ? { ...chosen, total: false, difference: null, reference: null } : chosen;
  const isSeveral = cases.networks.length > 1;
  // With several of its periods, one network is a choice, and else the chart takes all networks with a year.
  if (view === "years" && cases.networks.length === 1 && cases.periods.length > 1) return { ...cases, runs: cases.runs.length > 1 ? cases.runs : [] };
  const hasRoom = view !== "days" && view !== "sankey" && (view !== "map" || cases.difference !== null);
  const isKept = hasRoom && (isSeveral || cases.runs.length > 1);
  const found = isKept ? { ...cases, networks: isSeveral ? cases.networks : [] } : ofOneNetwork(cases);
  return isCompared(found) ? found : null;
}

/** Without other networks and runs, a chart in a report follows each run of its own network. */
export const ofOneNetwork = (cases: ShownCases): ShownCases => ({
  ...cases,
  networks: [],
  runs: [],
  difference: cases.difference === "network" || cases.difference === "run" ? null : cases.difference,
  reference: null,
});
