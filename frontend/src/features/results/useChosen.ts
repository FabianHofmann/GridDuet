import { useMemo } from "react";
import { useStore } from "../../core/store";
import { chosenOf, type Chosen } from "./chosen";

/** The selection, which the overview follows. */
export function useChosen(): Chosen {
  const selection = useStore((s) => s.session!.selection);
  const group = useStore((s) => s.session!.selected_group);
  const items = useStore((s) => s.items);
  return useMemo(() => chosenOf({ selection, selected_group: group }, items), [selection, group, items]);
}
