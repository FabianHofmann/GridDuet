import { createContext, useContext, useLayoutEffect } from "react";
import { create } from "zustand";

type Range = [number, number];
/** From west to east and from south to north. */
export type Box = [Range, Range];

/** What decides how large the marks of a map are, and what it shows of the world. */
export interface Reach {
  /** Only circles and lines of the same kind can share a scale. */
  circles: string;
  /** Of values that have a colour, and of sums. */
  low: number;
  high: number;
  most: number;
  /** Of the lower halves. */
  secondMost: number;
  count: number;
  lines: string;
  widest: number;
  box: Box | null;
}

const overlap = (a: Box, b: Box) => [0, 1].every((axis) => a[axis]![0] <= b[axis]![1] && b[axis]![0] <= a[axis]![1]);
const covers = (a: Box, b: Box) => [0, 1].every((axis) => a[axis]![0] <= b[axis]![0] && b[axis]![1] <= a[axis]![1]);

/** With all that overlap it, or overlap one that does. A map elsewhere would only make both small. */
function around(own: Box | null, others: Box[]): Box | null {
  // Without a place of its own, a map shows what the first one shows.
  const start = own ?? others[0];
  if (!start) return null;
  const next = others.find((box) => overlap(start, box) && !covers(start, box));
  return next ? around([0, 1].map((axis) => [Math.min(start[axis]![0], next[axis]![0]), Math.max(start[axis]![1], next[axis]![1])]) as Box, others) : start;
}

/** The reach of a map together with those beside it. */
export function together(own: Reach, others: Reach[]): Reach {
  const circles = [own, ...others.filter((other) => other.circles === own.circles)];
  const lines = [own, ...others.filter((other) => other.lines === own.lines)];
  return {
    ...own,
    low: Math.min(...circles.map(({ low }) => low)),
    high: Math.max(...circles.map(({ high }) => high)),
    most: Math.max(...circles.map(({ most }) => most)),
    secondMost: Math.max(...circles.map(({ secondMost }) => secondMost)),
    count: Math.max(...circles.map(({ count }) => count)),
    widest: Math.max(...lines.map(({ widest }) => widest)),
    box: around(own.box, others.flatMap(({ box }) => (box ? [box] : []))),
  };
}

/** The figure of a report that a map is in, and the first one of those side by side. */
export const BesideContext = createContext<{ id: string; row: string } | null>(null);

const useReaches = create<Record<string, { row: string; reach: Reach }>>(() => ({}));

/** Maps side by side in a report have the same scales and show the same area, so that they can be compared. */
export function useTogether(own: Reach): Reach {
  const place = useContext(BesideContext);
  const [id, row] = [place?.id, place?.row];
  const all = useReaches();
  useLayoutEffect(() => {
    if (id === undefined || row === undefined) return;
    useReaches.setState({ [id]: { row, reach: own } });
  }, [id, row, own]);
  useLayoutEffect(
    () => () => {
      if (id !== undefined) useReaches.setState(({ [id]: _, ...others }) => others, true);
    },
    [id],
  );
  const others = Object.entries(all).filter(([key, other]) => key !== id && other.row === row);
  return row === undefined ? own : together(own, others.map(([, { reach }]) => reach));
}
