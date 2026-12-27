import { create } from "zustand";
import { refKey } from "./catalogue";
import type { Ref } from "./generated";
import { useStore } from "./store";

interface Opened {
  /** In the window. */
  x: number;
  y: number;
  /** What it is about, which may not be selected yet. */
  items: Ref[];
}

/** The menu of what is selected, which opens with a right-click or with a button. */
export const useMenu = create<{ opened: Opened | null }>(() => ({ opened: null }));
export const closeMenu = () => useMenu.setState({ opened: null });

export function areSelected(items: Ref[], selection: Ref[]) {
  const keys = new Set(selection.map(refKey));
  return items.every((item) => keys.has(refKey(item)));
}

type Click = Pick<MouseEvent, "clientX" | "clientY" | "preventDefault">;

/** Open the menu for something. If it is not selected yet, `pick` selects it, and only that. */
export function openMenu(event: Click, refs: Ref[], pick: () => unknown) {
  event.preventDefault();
  const { session, draft, items: real } = useStore.getState();
  // What the agent only proposes cannot be selected.
  const known = new Set(real.map(refKey));
  const items = refs.filter((ref) => known.has(refKey(ref)));
  // A click gives the new component its bus.
  if (draft || items.length === 0) return;
  if (!areSelected(items, session?.selection ?? [])) pick();
  useMenu.setState({ opened: { x: event.clientX, y: event.clientY, items } });
}
