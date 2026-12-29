import { flushSync } from "react-dom";
import { create } from "zustand";

/** The lists of the panel on the left, which share one place below the cases. */
export const LISTS = { groups: "Groups", component_lists: "Components" } as const;
export type List = keyof typeof LISTS;

const KEY = "gridduet left";
const WIDTH = "gridduet left width";
export const NARROWEST = 200;
export const WIDEST = 480;
const within = (width: number) => Math.round(Math.min(WIDEST, Math.max(NARROWEST, width)));

/** How the panel on the left looks. Whether it is folded and its width stay in this browser. Without a width, it has the usual one. */
export const useLeft = create<{ isFolded: boolean; width: number | null; list: List }>(() => ({
  isFolded: localStorage.getItem(KEY) === "folded",
  width: Number(localStorage.getItem(WIDTH)) ? within(Number(localStorage.getItem(WIDTH))) : null,
  list: "groups",
}));

/** In windows that are narrower than this, the panel leaves too little room. See also style.css. */
export const LEFT_IS_NARROW = window.matchMedia("(max-width: 739px)");
export const isLeftFolded = () => localStorage.getItem(KEY) === "folded";

export function foldLeft(isFolded: boolean) {
  // What one does in a narrow window says nothing about a wide one.
  if (!LEFT_IS_NARROW.matches) localStorage.setItem(KEY, isFolded ? "folded" : "open");
  useLeft.setState({ isFolded });
}

export function widenLeft(wanted: number | null) {
  const width = wanted === null ? null : within(wanted);
  if (width === null) localStorage.removeItem(WIDTH);
  else localStorage.setItem(WIDTH, String(width));
  useLeft.setState({ width });
}

export const showList = (list: List) => useLeft.setState({ list });

/** Open the panel at once, so that something in it can take the cursor. */
export const openLeft = () => flushSync(() => foldLeft(false));
