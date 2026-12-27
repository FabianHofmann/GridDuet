import { create } from "zustand";
import { useMemo } from "react";
import { caseChoices } from "./cases";
import { scaleChange, type Rgb } from "./colors";
import type { ElementChange, ExplainedChanges, OneCase, Ref, SessionState } from "./generated";
import { useStore } from "./store";

/** What differs between two cases, for all views that show some of it. */
export const useChanges = create<{
  /** What to compare. Null leaves it to the server: what the statistics compare. */
  before: OneCase | null;
  after: OneCase | null;
  /** Whether the view that compares them is open. */
  isOpen: boolean;
  /** The drawing above that view has the colours of the change. */
  isDrawn: boolean;
  /** The answer to that, or null while there is none. */
  data: ExplainedChanges | null;
  isCurrent: boolean;
}>(() => ({ before: null, after: null, isOpen: false, isDrawn: true, data: null, isCurrent: false }));

/** Whether the drawing shows the change now. Any other view draws the results. */
export function useIsDrawing() {
  const hasResults = useStore((s) => s.results !== null);
  return useChanges(({ isOpen, isDrawn, data }) => hasResults && isOpen && isDrawn && Boolean(data?.has_results));
}

export const drawChanges = (isDrawn: boolean) => useChanges.setState({ isDrawn });

/** The name of its network counts only if several are open. */
export function nameOf({ network, scenario, period }: OneCase) {
  const { networks } = useStore.getState().session!;
  const name = networks.length > 1 ? networks.find(({ id }) => id === network)?.name : null;
  return [name, scenario, period].filter((one) => one != null).join(", ");
}

/** Whether there are two cases to compare. */
export function hasCases(session: SessionState) {
  const { scenarios, periods } = caseChoices(session, session.results !== null);
  return session.networks.length > 1 || scenarios.length > 1 || periods.length > 1;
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
  }, [data, isShown, withResults]);
}
