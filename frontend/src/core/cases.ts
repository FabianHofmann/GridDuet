import type { OpenNetwork, SessionState, ShownCases } from "./generated";

/** What there is to compare in the chosen networks, and what is chosen of it. */
export interface CaseChoices {
  scenarios: string[];
  periods: number[];
  /** The ones that all other views show. */
  scenario: string | null;
  period: number | null;
  cases: ShownCases;
}

/** After undo, the results can still have scenarios and periods that the network has not. */
export function caseChoices({ parts, results, network, networks }: SessionState, isOutput: boolean): CaseChoices {
  const known = isOutput && results ? results.cases : parts.cases;
  const others = networks.filter(({ id }) => id !== network.id && known.networks.includes(id));
  // A network without results stays chosen. The statistics say that it has none.
  const { networks: chosen, difference } = parts.cases;
  const cases = {
    ...known,
    networks: chosen,
    difference: difference === "network" && chosen.length > 1 ? difference : known.difference,
  };
  const all = <T,>(own: T[], of: (other: OpenNetwork) => T[]) => [...new Set([...own, ...others.flatMap(of)])];
  if (isOutput && results)
    return {
      scenarios: all(results.scenarios, (other) => other.scenarios),
      periods: all(results.periods, (other) => other.periods).sort((a, b) => a - b),
      scenario: results.scenario,
      period: results.period,
      cases,
    };
  return {
    scenarios: all(
      parts.scenarios.map(({ name }) => name),
      (other) => other.scenarios,
    ),
    periods: all(
      parts.periods.map(({ year }) => year),
      (other) => other.periods,
    ).sort((a, b) => a - b),
    scenario: parts.scenario,
    period: parts.period,
    cases,
  };
}

/** How many of each the statistics compare, also counting what adds up others. */
export const countOf = ({ networks, scenarios, expected, periods, total }: ShownCases) => ({
  network: networks.length,
  scenario: scenarios.length + Number(expected),
  period: periods.length + Number(total),
});

/** The next choice after a click. With `add`, it joins the others, or leaves them. */
export function pickCase<T>(chosen: T[], name: T, add: boolean): T[] {
  if (!add) return [name];
  return chosen.includes(name) ? chosen.filter((one) => one !== name) : [...chosen, name];
}
