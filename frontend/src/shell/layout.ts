import { create } from "zustand";

/** How much of the bottom panel, or of the pane below the agent, is open. Folded, only its tabs are left. */
export type Size = "folded" | "normal" | "tall";
export const useLayout = create<{ bottom: Size }>(() => ({ bottom: "folded" }));
export const setBottom = (bottom: Size) => useLayout.setState({ bottom });
