import { create } from "zustand";
import { refKey } from "./catalogue";
import type { Ref, SessionState } from "./generated";
import { useStore } from "./store";

/** What was clicked in a chart: the bar of a group, one part of it, or that part in all groups. */
export interface Mark {
  /** The keys by what they are grouped by. */
  groups: Record<string, string[]>;
  label: string;
  /** What is behind it. */
  refs?: string[];
}

interface Made {
  marks: Mark[];
  /** What is selected with them. */
  selected: string[];
  /** What the page knew then. The news of the selection can come after the answer. */
  known: SessionState | null;
  network: number | null;
}
const useMade = create<Made>(() => ({ marks: [], selected: [], known: null, network: null }));

const sameMark = (a: Mark, b: Mark) => JSON.stringify(a.groups) === JSON.stringify(b.groups);

/** The marks count for as long as nothing else is selected. */
function current(): Made | null {
  const made = useMade.getState();
  const session = useStore.getState().session;
  if (!session || session.network.id !== made.network) return null;
  if (session === made.known) return made;
  const selected = session.selection.map(refKey).sort();
  return session.charted && JSON.stringify(selected) === JSON.stringify(made.selected) ? made : null;
}

/** To call before a mark is selected. What it returns takes the selection that this has made. */
export function startMark(mark: Mark, add: boolean) {
  const before = add ? current() : null;
  return (found: Ref[], selection: Ref[]) => {
    const others = (before?.marks ?? []).filter((one) => !sameMark(one, mark));
    const selected = selection.map(refKey).sort();
    // A click can take away what another mark has, too.
    const left = new Set(selected);
    const marks = [...others, { ...mark, refs: found.map(refKey) }].filter(({ refs }) => refs!.every((ref) => left.has(ref)));
    const known = useStore.getState().session!;
    useMade.setState({ marks, selected, known, network: known.network.id });
  };
}

/** The marks that were clicked in the charts, if they are selected. */
export function useMarks(): Mark[] {
  useMade();
  useStore((s) => s.session);
  return current()?.marks ?? [];
}

/** What to call the selection after its marks, or null if they are not all of it. */
export function useMarkedNames(): string[] | null {
  const marks = useMarks();
  const all = new Set(marks.flatMap(({ refs }) => refs ?? []));
  return marks.length > 0 && current()!.selected.every((ref) => all.has(ref)) ? marks.map(({ label }) => label) : null;
}

/** Whether one of them has these keys, each by what it is grouped by, and no others. */
export function isAmong(marks: Mark[], keys: [string | null, string | null][]) {
  const wanted = keys.filter(([, key]) => key !== null);
  return marks.some(
    ({ groups }) =>
      Object.keys(groups).length === wanted.length && wanted.every(([by, key]) => by && groups[by]?.includes(key!)),
  );
}
