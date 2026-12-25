import { useMemo } from "react";
import type { Ref, SessionState } from "../../core/generated";
import { useStore } from "../../core/store";

export interface Chosen {
  /** What is selected and has results, or null for the whole network. */
  refs: Ref[] | null;
  /** How to call it in a sentence. */
  name: string;
}

export const nameOf = (refs: Ref[]) =>
  refs.length === 1 ? refs[0]!.name : `${refs.length.toLocaleString()} components`;

export function chosenOf({ selection, selected_group: group }: Pick<SessionState, "selection" | "selected_group">): Chosen {
  // A constraint has no results of its own.
  const refs = selection
    .filter(({ type }) => type !== "GlobalConstraint")
    .map(({ type, name }) => ({ type, name }));
  if (refs.length === 0) return { refs: null, name: "Whole network" };
  return { refs, name: group && refs.length > 1 ? group.label || nameOf(refs) : nameOf(refs) };
}

/** The selection, which the overview follows. */
export function useChosen(): Chosen {
  const selection = useStore((s) => s.session!.selection);
  const group = useStore((s) => s.session!.selected_group);
  return useMemo(() => chosenOf({ selection, selected_group: group }), [selection, group]);
}
