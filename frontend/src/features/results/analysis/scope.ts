import { useMemo } from "react";
import type { Ref } from "../../../core/generated";
import { select, useStore } from "../../../core/store";
import { chosenOf, type Chosen } from "../chosen";
import { useChosen } from "../useChosen";

/**
 * What the charts show, and what was selected in them since, if anything. They show only
 * what is selected. A click on a chart selects, too, but must not take away the other
 * marks. So they stay as they are until something is selected elsewhere.
 */
export function useScope(): { shown: Chosen; picked: Chosen | null } {
  const chosen = useChosen();
  const charted = useStore((s) => s.session!.charted);
  const items = useStore((s) => s.items);
  const kept = useMemo(() => charted && chosenOf(charted, items), [charted, items]);
  return kept ? { shown: kept, picked: chosen } : { shown: chosen, picked: null };
}

/** Select what is behind a mark of a chart, which stays as it is. */
export function pickInChart(refs: Ref[], add: boolean) {
  // What the chart shows is selected before the first click, and is no part of the choice.
  const isFirst = !useStore.getState().session!.charted;
  select(refs, add && !isFirst, true);
}

/** Show only the selection, also if it was made in a chart. */
export const showSelection = () => select(useStore.getState().session!.selection);
