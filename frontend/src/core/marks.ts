import { create } from "zustand";
import { refKey } from "./catalogue";
import type { Ref, SessionState } from "./generated";
import { useStore } from "./store";

/** What was clicked in a chart: the bar of a group, one part of it, or that part in all groups. */
export interface Mark {
  /** The keys by what they are grouped by. */
  groups: Record<string, string[]>;
  label: string;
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
  return (selection: Ref[]) => {
    const marks = before?.marks ?? [];
    const others = marks.filter((one) => !sameMark(one, mark));
    // All behind it can be selected already, by other marks. Then the click has taken it away.
    const isLess = before !== null && selection.length < before.selected.length;
    const left = others.length < marks.length ? others : isLess ? [] : [...marks, mark];
    const known = useStore.getState().session!;
    const selected = selection.map(refKey).sort();
    useMade.setState({ marks: left, selected, known, network: known.network.id });
  };
}

/** The marks that were clicked in the charts, if they are what is selected. */
export function useMarks(): Mark[] {
  useMade();
  useStore((s) => s.session);
  return current()?.marks ?? [];
}
