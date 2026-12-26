import type { SessionState, ShownCases } from "./generated";

/** What there is to compare, and what is chosen of it. */
export interface CaseChoices {
  scenarios: string[];
  periods: number[];
  /** The ones that all other views show. */
  scenario: string | null;
  period: number | null;
  cases: ShownCases;
}

/** After undo, the results can still have scenarios and periods that the network has not. */
export function caseChoices({ parts, results }: SessionState, isOutput: boolean): CaseChoices {
  if (isOutput && results)
    return {
      scenarios: results.scenarios,
      periods: results.periods,
      scenario: results.scenario,
      period: results.period,
      cases: results.cases,
    };
  return {
    scenarios: parts.scenarios.map(({ name }) => name),
    periods: parts.periods.map(({ year }) => year),
    scenario: parts.scenario,
    period: parts.period,
    cases: parts.cases,
  };
}

/** How many scenarios and periods the statistics compare, also counting what adds up others. */
export const countOf = ({ scenarios, expected, periods, total }: ShownCases) => ({
  scenario: scenarios.length + Number(expected),
  period: periods.length + Number(total),
});

/** The next choice after a click. With `add`, it joins the others, or leaves them. */
export function pickCase<T>(chosen: T[], name: T, add: boolean): T[] {
  if (!add) return [name];
  return chosen.includes(name) ? chosen.filter((one) => one !== name) : [...chosen, name];
}
