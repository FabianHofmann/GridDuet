import { useMemo } from "react";
import { useStore } from "../../core/store";
import { chosenOf, type Chosen } from "./chosen";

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
