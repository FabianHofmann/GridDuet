import { flushSync } from "react-dom";
import { create } from "zustand";
import { useArea } from "./area";

/** The lists of the panel on the left, which share one place below the cases. Only the report has an outline. */
export const LISTS = { outline: "Outline", groups: "Groups", component_lists: "Components" } as const;
export type List = keyof typeof LISTS;

const KEY = "gridduet left";
const WIDTH = "gridduet left width";
export const NARROWEST = 200;
export const WIDEST = 480;
const within = (width: number) => Math.round(Math.min(WIDEST, Math.max(NARROWEST, width)));

/** How the panel on the left looks. Whether it is folded and its width stay in this browser. Without a width, it has the usual one. */
export const useLeft = create<{ isFolded: boolean; width: number | null; list: Exclude<List, "outline">; hasOutline: boolean }>(() => ({
  isFolded: localStorage.getItem(KEY) === "folded",
  width: Number(localStorage.getItem(WIDTH)) ? within(Number(localStorage.getItem(WIDTH))) : null,
  list: "groups",
  hasOutline: true,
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

/** The report opens with its outline, until one chooses another list there. */
export const showList = (list: List) =>
  useLeft.setState(list === "outline" ? { hasOutline: true } : useArea.getState().group === "report" ? { list, hasOutline: false } : { list });

export const useList = (): List => {
  const { list, hasOutline } = useLeft();
  const isReport = useArea(({ group }) => group === "report");
  return isReport && hasOutline ? "outline" : list;
};

/** Open the panel at once, so that something in it can take the cursor. */
export const openLeft = () => flushSync(() => foldLeft(false));
