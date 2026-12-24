import { create } from "zustand";
import { useStore } from "./store";

/** Whether edits change only the shown scenario, or all of them. */
export const useScope = create<{ onlyShown: boolean }>(() => ({ onlyShown: false }));

/** What each edit of values sends along: the scenario that it changes, or null for all. */
export const editedScenario = () =>
  useScope.getState().onlyShown ? (useStore.getState().session?.parts.scenario ?? null) : null;

/** The snapshots of the shown period. */
export const useResultSnapshots = () =>
  useStore(({ session }) => session!.results?.snapshots ?? session!.network.snapshots);
