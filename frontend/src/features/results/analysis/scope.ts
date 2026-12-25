import { create } from "zustand";
import type { Ref } from "../../../core/generated";
import { refKey } from "../../../core/preview";
import { select, useStore } from "../../../core/store";
import { chosenOf, useChosen, type Chosen } from "../chosen";

/**
 * The charts show only what is selected. A click on a chart selects, too, but must not
 * take away the other marks. So the charts keep what they showed until something else is
 * selected.
 */
const usePicked = create<{ picked: string; kept: Chosen } | { picked: null }>(() => ({ picked: null }));

const keyOf = (refs: Ref[]) => refs.map(refKey).sort().join("\n");
const forget = () => usePicked.setState({ picked: null }, true);

useStore.subscribe(({ session }, before) => {
  if (session?.selection === before.session?.selection) return;
  const { picked } = usePicked.getState();
  if (picked !== null && picked !== keyOf(session?.selection ?? [])) forget();
});

/** What the charts show now. */
export function scope(): Chosen {
  const picked = usePicked.getState();
  return picked.picked === null ? chosenOf(useStore.getState().session!) : picked.kept;
}

/** What the charts show, and what was selected in them since, if anything. */
export function useScope(): { shown: Chosen; picked: Chosen | null } {
  const chosen = useChosen();
  const picked = usePicked();
  if (picked.picked === null) return { shown: chosen, picked: null };
  return { shown: picked.kept, picked: chosen };
}

/** Select what is behind a mark of a chart, which stays as it is. */
export function pickInChart(refs: Ref[], add: boolean) {
  const kept = scope();
  select(refs, add);
  const { selection } = useStore.getState().session!;
  if (selection.length > 0) usePicked.setState({ picked: keyOf(selection), kept }, true);
}

/** Show only the selection, also if it was made in a chart. */
export const showSelection = forget;
