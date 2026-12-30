import { create } from "zustand";
import { useMemo } from "react";
import { batchOf, caseChoices, runName } from "./cases";
import { scaleChange, type Rgb } from "./colors";
import type { ElementChange, ExplainedChanges, KeptChanges, OneCase, Ref, SessionState } from "./generated";
import { useStore } from "./store";
import { useTheme } from "./theme";

/** The two cases whose difference the overview has in its colours, chosen by the agent. */
export const useChanges = create<{
  pair: { before: OneCase; after: OneCase } | null;
  /** What differs between them, or null while there is no answer. */
  data: ExplainedChanges | null;
}>(() => ({ pair: null, data: null }));

/** Whether the drawing of the overview shows the change now. */
export function useIsDrawing() {
  const hasResults = useStore((s) => s.results !== null);
  const network = useStore((s) => s.session?.network.id);
  // A third network can have buses of the same names, but none of these changes.
  return useChanges(
    ({ pair, data }) =>
      hasResults && pair !== null && [pair.before.network, pair.after.network].includes(network) && Boolean(data?.has_results),
  );
}

// Whoever chooses a moment wants to see it, and the change is about the whole period.
useStore.subscribe(({ moment }, before) => {
  if (moment && moment.index !== before.moment?.index && useChanges.getState().pair) drawChanges(null);
});

export const drawChanges = (pair: { before: OneCase; after: OneCase } | null) => useChanges.setState({ pair, data: null });

/** The name of its network counts only if several are open. */
export function nameOf({ network, run, scenario, period }: OneCase) {
  const { networks } = useStore.getState().session!;
  const name = networks.length > 1 ? networks.find(({ id }) => id === network)?.name : null;
  return [name, run, scenario, period].filter((one) => one != null).join(", ");
}

/** What to compare: the names of several networks, runs, scenarios or periods, or none. */
export function comparable(session: SessionState): string[] {
  const { scenarios, periods, cases } = caseChoices(session, session.results !== null);
  const named = (ids: number[]) => session.networks.filter(({ id }) => ids.includes(id)).map(({ name }) => name);
  const several = (lists: string[][]) => lists.find((names) => names.length > 1);
  // The values between the ends of a sensitivity follow from both.
  const runs = [...new Set([cases.runs[0], cases.runs.at(-1)])]
    .filter((run) => run !== undefined)
    .map((run) => runName(batchOf(session), run));
  return (
    several([named(cases.networks), runs, cases.scenarios, cases.periods.map(String)]) ??
    several([named(session.networks.map(({ id }) => id)), scenarios, periods.map(String)]) ??
    []
  );
}

/** The ids of the two networks of a comparison that a report keeps, or null while the other one is not open. */
export const networksOf = (kept: KeptChanges, { network }: SessionState) =>
  kept.other === null ? null : kept.networks.map((_, i) => (i === kept.own ? network.id : kept.other)) as [number, number];

/** The names of the networks of two cases, or null if it is one network. */
export function namesOf(before: OneCase, after: OneCase): [string, string] | null {
  if (before.network === after.network) return null;
  const { networks } = useStore.getState().session!;
  const name = ({ network }: OneCase) => networks.find(({ id }) => id === network)?.name ?? "";
  return [name(before), name(after)];
}

/** How a change reads in a tip: `use 20 % → 45 %`. */
export interface DrawnChange {
  color: Rgb;
  /** From 0 to 1, compared with the largest change. */
  size: number;
  text: string;
}

const number = (value: unknown) => (typeof value === "number" ? value : null);
const isBus = ({ type }: ElementChange) => type === "Bus";

/**
 * Where the colours end: the largest change of the use of a branch, with the key null, and of
 * the prices for each unit, such as MWh or t. One for all would hide those of the smaller ones.
 */
export function largest(elements: ElementChange[]): Map<string | null, number> {
  const found = new Map<string | null, number>();
  for (const { unit, before, after } of elements) {
    const [a, b] = [number(before), number(after)];
    if (a !== null && b !== null) found.set(unit, Math.max(found.get(unit) ?? 0, Math.abs(b - a)));
  }
  return found;
}

const inWords = (one: ElementChange, value: number) =>
  isBus(one) ? value.toFixed(2) : `${Math.round(value * 100)} %`;

/** What each bus and branch looks like while the drawing shows changes, else null. */
export function useDrawnChanges(withResults = true): ((ref: Pick<Ref, "name"> & { type: string }) => DrawnChange | null) | null {
  const data = useChanges((s) => s.data);
  const isShown = useIsDrawing();
  const { isDark } = useTheme();
  return useMemo(() => {
    if (!withResults || !isShown || !data) return null;
    const most = largest(data.elements);
    const known = new Map<string, DrawnChange>();
    for (const one of data.elements) {
      const [before, after] = [number(one.before), number(one.after)];
      if (before === null || after === null) continue;
      const end = most.get(one.unit) ?? 0;
      const change = end > 0 ? (after - before) / end : 0;
      known.set(`${one.type}/${one.name}`, {
        color: scaleChange(change),
        size: Math.abs(change),
        text: `${isBus(one) ? "mean price" : "mean use"} ${inWords(one, before)} → ${inWords(one, after)}`,
      });
    }
    return ({ type, name }) => known.get(`${type}/${name}`) ?? null;
  }, [data, isShown, withResults, isDark]);
}
