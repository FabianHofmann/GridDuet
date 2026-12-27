import { create } from "zustand";
import { openPanel } from "./opened";

/** Whether the overview of the results also says what drives them. */
export const useExplained = create<{ isOpen: boolean }>(() => ({ isOpen: false }));
export const setExplained = (isOpen: boolean) => useExplained.setState({ isOpen });

/** Show what drives the results of the selection, from anywhere. */
export function explain() {
  setExplained(true);
  openPanel("overview");
}
