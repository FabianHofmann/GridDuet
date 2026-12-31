import { useMemo } from "react";
import { useStore } from "./store";
import type { Shown } from "./generated";
import { chosenOf, type Chosen } from "./chosen";

/** The selected limits, or null if anything else is selected. They have a price, but no other results.
    `inCharts` takes those that the charts show, see `useScope`. */
export function useChosenLimits(inCharts = false): Shown[] | null {
  const selection = useStore(({ session }) => ((inCharts && session!.charted) || session!).selection);
  return useMemo(() => {
    const isLimit = selection.length > 0 && selection.every(({ type }) => type === "GlobalConstraint");
    return isLimit ? selection.map(({ type, name }) => ({ type, name })) : null;
  }, [selection]);
}

/** The selection, which the overview follows. */
export function useChosen(): Chosen {
  const selection = useStore((s) => s.session!.selection);
  const selected_groups = useStore((s) => s.session!.selected_groups);
  const selected_components = useStore((s) => s.session!.selected_components);
  const items = useStore((s) => s.items);
  return useMemo(
    () => chosenOf({ selection, selected_groups, selected_components }, items),
    [selection, selected_groups, selected_components, items],
  );
}
