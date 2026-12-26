import { countOf } from "../../../core/cases";
import type { AnalysisChoices, ShownCases } from "../../../core/generated";
import type { View } from "./state";

type MetricChoice = AnalysisChoices["metrics"][number];
const OVER_TIME: View[] = ["time", "duration", "days"];
/** These have room for one case only. */
const SINGLE: View[] = ["days", "map"];

/** What a chart can show of the chosen cases, and what it must say about the others. */
export function casesOf(cases: ShownCases, view: View, metric: MetricChoice, groupBy: string) {
  const isOverTime = OVER_TIME.includes(view);
  let next = cases;
  let note: string | null = null;
  if (cases.total && (isOverTime || !metric.adds_up_over_periods)) {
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
  const count = countOf(next);
  if (metric.same_in_scenarios && count.scenario > 1 && groupBy !== "scenario") {
    const first = next.scenarios[0];
    next = { ...next, scenarios: first === undefined ? [] : [first], expected: first === undefined };
    note = "The same in all scenarios, because it is decided before one of them comes true";
  }
  if (SINGLE.includes(view) && (countOf(next).scenario > 1 || countOf(next).period > 1)) {
    next = {
      scenarios: next.scenarios.slice(0, 1),
      expected: next.scenarios.length === 0 && next.expected,
      periods: next.periods.slice(0, 1),
      total: next.periods.length === 0 && next.total,
      difference: null,
    };
    note = `This chart has room for one case and shows ${namesOf(next).join(", ")}`;
  }
  const left = countOf(next);
  if (next.difference && left[next.difference] < 2) next = { ...next, difference: null };
  return { cases: next, note, problem: null };
}

const namesOf = ({ scenarios, expected, periods, total }: ShownCases) => [
  ...scenarios,
  ...(expected ? ["the expected value"] : []),
  ...periods.map(String),
  ...(total ? ["all periods"] : []),
];

/** What the values can be subtracted from: the first scenario and the first period. */
export function references(cases: ShownCases) {
  const count = countOf(cases);
  const found: { key: "scenario" | "period"; name: string }[] = [];
  if (count.scenario > 1) found.push({ key: "scenario", name: cases.scenarios[0] ?? "Expected" });
  if (count.period > 1) found.push({ key: "period", name: String(cases.periods[0] ?? "All periods") });
  return found;
}

/** Parts that belong to the same case, in the order of the cases. */
export function byCase<T extends { case: string }>(parts: T[]): [string, T[]][] {
  return [...Map.groupBy(parts, (part) => part.case)];
}
