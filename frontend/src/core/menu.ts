import { create } from "zustand";
import type { Ref } from "./generated";
import { sameRef, useStore } from "./store";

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

type Click = Pick<MouseEvent, "clientX" | "clientY" | "preventDefault">;

/** Open the menu for something. If it is not selected yet, `pick` selects it, and only that. */
export function openMenu(event: Click, items: Ref[], pick: () => unknown) {
  event.preventDefault();
  const { session, draft } = useStore.getState();
  // A click gives the new component its bus.
  if (draft || items.length === 0) return;
  const selection = session?.selection ?? [];
  if (!items.every((item) => selection.some((ref) => sameRef(ref, item)))) pick();
  useMenu.setState({ opened: { x: event.clientX, y: event.clientY, items } });
}
