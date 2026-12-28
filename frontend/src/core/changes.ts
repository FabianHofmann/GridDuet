import { create } from "zustand";
import { useMemo } from "react";
import { scaleChange, type Rgb } from "./colors";
import type { ElementChange, ExplainedChanges, OneCase, Ref, SessionState } from "./generated";
import { useStore } from "./store";

/** What the two cases of a view differ in: *Compare* has networks, and *Pathway* periods. */
export type By = "network" | "period";
export interface Pair {
  before: OneCase;
  after: OneCase;
}

/** What differs between two cases, for all views that show some of it. */
export const useChanges = create<{
  /** The view that is open. */
  by: By | null;
  /** What each view compares. Null leaves it to the server. */
  chosen: Record<By, Pair | null>;
  /** The drawing above the view has the colours of the change. */
  isDrawn: boolean;
  /** The last answer for each view, and the question that it answers. */
  answers: Partial<Record<By, { data: ExplainedChanges; asked: string }>>;
  /** What the open view asks now. */
  asked: string;
}>(() => ({ by: null, chosen: { network: null, period: null }, isDrawn: true, answers: {}, asked: "" }));

/** What the open view shows. */
export const useOpenChanges = () => useChanges(({ by, answers }) => (by && answers[by]?.data) ?? null);

export const compare = (by: By, pair: Pair | null) =>
  useChanges.setState(({ chosen }) => ({ chosen: { ...chosen, [by]: pair } }));

/** Whether the drawing shows the change now. Any other view draws the results. */
export function useIsDrawing() {
  const hasResults = useStore((s) => s.results !== null);
  const isDrawn = useChanges((s) => s.isDrawn);
  const data = useOpenChanges();
  return hasResults && isDrawn && Boolean(data?.has_results);
}

export const drawChanges = (isDrawn: boolean) => useChanges.setState({ isDrawn });

/** What to call both cases: by what differs. The rest is the same in both. */
export function namesOf({ before, after }: Pair) {
  const { networks } = useStore.getState().session!;
  const partsOf = ({ network, scenario, period }: OneCase) => [
    networks.find(({ id }) => id === network)?.name ?? null,
    scenario ?? null,
    period == null ? null : String(period),
  ];
  const [one, other] = [partsOf(before), partsOf(after)];
  const name = (own: (string | null)[]) => own.filter((part, i) => part !== null && one[i] !== other[i]).join(", ");
  const same = one.filter((part, i) => part !== null && part === other[i] && (i > 0 || networks.length > 1));
  return { before: name(one), after: name(other), same: same.join(", ") };
}

export const hasNetworks = ({ networks }: SessionState) => networks.length > 1;
export const hasPeriods = (session: SessionState) => periodsOf(session).length > 1;
/** Those of the shown network, from its results if it has some. */
export const periodsOf = ({ parts, results }: SessionState) => results?.periods ?? parts.periods.map(({ year }) => year);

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
  const data = useOpenChanges();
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
