import type { OneCase, OpenNetwork, SessionState, ShownCases, SweepInfo, WorkflowInfo } from "./generated";

/** What there is to compare in the chosen networks, and what is chosen of it. */
export interface CaseChoices {
  scenarios: string[];
  periods: number[];
  /** The ones that all other views show. */
  scenario: string | null;
  period: number | null;
  /** The run of the sensitivity or workflow in words, such as `CO2 limit 40,000`, or null for the network itself. */
  run: string | null;
  cases: ShownCases;
}

/** Runs that belong together: of a sensitivity or of a workflow. */
export type Batch = SweepInfo | WorkflowInfo;

/** The last ones of the shown network. */
export const batchOf = ({ sensitivity, workflow }: SessionState): Batch | null => sensitivity ?? workflow;

/** The runs that have results, in their order. */
export const solvedRuns = (batch: Batch | null) =>
  (batch?.runs ?? []).filter(({ status }) => status === "solved").map(({ name }) => name);

/** A run in words, such as `CO2 limit 40,000`. */
export const runName = (batch: Batch | null, run: string) => `${batch ? `${batch.title} ` : ""}${run}`;

/** After undo, the results can still have scenarios and periods that the network has not. */
export function caseChoices(session: SessionState, isOutput: boolean): CaseChoices {
  const { parts, results, network, networks } = session;
  const known = isOutput && results ? results.cases : parts.cases;
  const others = networks.filter(({ id }) => id !== network.id && known.networks.includes(id));
  // A network without results stays chosen. The statistics say that it has none.
  const { networks: chosen, difference } = parts.cases;
  const cases = {
    ...known,
    networks: chosen,
    // The inputs are those of the network, whatever was varied in a run.
    runs: isOutput && results ? results.cases.runs : [],
    reference: parts.cases.reference,
    difference: difference === "network" && chosen.length > 1 ? difference : known.difference,
  };
  const all = <T,>(own: T[], of: (other: OpenNetwork) => T[]) => [...new Set([...own, ...others.flatMap(of)])];
  if (isOutput && results)
    return {
      scenarios: all(results.scenarios, (other) => other.scenarios),
      periods: all(results.periods, (other) => other.periods).sort((a, b) => a - b),
      scenario: results.scenario,
      period: results.period,
      run: results.run === null ? null : runName(batchOf(session), results.run),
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
    run: null,
    cases,
  };
}

/** How many of each the statistics compare, also counting what adds up others. */
export const countOf = ({ networks, runs, scenarios, expected, periods, total }: ShownCases) => ({
  network: networks.length,
  run: runs.length,
  scenario: scenarios.length + Number(expected),
  period: periods.length + Number(total),
});

/** The next choice after a click. With `add`, it joins the others, or leaves them. */
export function pickCase<T>(chosen: T[], name: T, add: boolean): T[] {
  if (!add) return [name];
  return chosen.includes(name) ? chosen.filter((one) => one !== name) : [...chosen, name];
}

/** From one case to another in words. What both have in common comes last. */
export function between(before: OneCase, after: OneCase, networks: [string, string] | null) {
  const pairs = [networks, [before.run, after.run], [before.scenario, after.scenario], [before.period, after.period]].filter(
    (pair) => pair !== null && pair.some((one) => one != null),
  ) as [unknown, unknown][];
  const differing = pairs.filter(([a, b]) => a !== b);
  const same = pairs.filter(([a, b]) => a === b).map(([a]) => a);
  const side = (i: 0 | 1) => differing.map((pair) => pair[i]).filter((one) => one != null).join(", ");
  return `from ${side(0) || "none"} to ${side(1) || "none"}${same.length ? ` (${same.join(", ")})` : ""}`;
}
