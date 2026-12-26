import { create } from "zustand";
import { useMemo } from "react";
import { scaleChange, type Rgb } from "./colors";
import type { ElementChange, ExplainedChanges, OneCase, Ref } from "./generated";

/** What differs between two cases, for all views that show some of it. */
export const useChanges = create<{
  /** What to compare. Null leaves it to the server: what the statistics compare. */
  before: OneCase | null;
  after: OneCase | null;
  /** The drawings with results have the colours of the change. */
  isDrawn: boolean;
  /** The answer to that, or null while there is none. */
  data: ExplainedChanges | null;
  isCurrent: boolean;
}>(() => ({ before: null, after: null, isDrawn: false, data: null, isCurrent: false }));

export const drawChanges = (isDrawn: boolean) => useChanges.setState({ isDrawn });

export const nameOf = ({ scenario, period }: OneCase) => [scenario, period].filter((one) => one != null).join(", ");

/** How a change reads in a tip: `use 20 % → 45 %`. */
export interface DrawnChange {
  color: Rgb;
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
  const { data, isDrawn } = useChanges();
  return useMemo(() => {
    if (!withResults || !isDrawn || !data?.has_results) return null;
    const most = largest(data.elements);
    const known = new Map<string, DrawnChange>();
    for (const one of data.elements) {
      const [before, after] = [number(one.before), number(one.after)];
      if (before === null || after === null) continue;
      const end = most.get(one.unit) ?? 0;
      known.set(`${one.type}/${one.name}`, {
        color: scaleChange(end > 0 ? (after - before) / end : 0),
        text: `${isBus(one) ? "mean price" : "mean use"} ${inWords(one, before)} → ${inWords(one, after)}`,
      });
    }
    return ({ type, name }) => known.get(`${type}/${name}`) ?? null;
  }, [data, isDrawn, withResults]);
}
