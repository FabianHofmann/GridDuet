import { useEffect } from "react";
import { create } from "zustand";
import { callAction } from "../../core/api";
import type { OptimizationSettings, SetOptimizationSettingsArgs } from "../../core/generated";
import { act, inputsVersion, showError, useStore } from "../../core/store";

/** The arguments of the optimization that the shown network has. */
export const useNetworkSettings = create<{
  /** A new object each time they are read. */
  found: OptimizationSettings | null;
  /** How many changes the server has answered. */
  answered: number;
}>(() => ({ found: null, answered: 0 }));

/** The settings that the tab *Time* has. */
export const TIME = ["snapshots", "grouped_hours"];

/** Change some of them. False if the server refuses. */
export async function change(given: SetOptimizationSettingsArgs): Promise<boolean> {
  const isDone = await act("set_optimization_settings", given);
  // They are read again even if an undo came so soon that nothing seems to have changed.
  useNetworkSettings.setState(({ answered }) => ({ answered: answered + 1 }));
  return isDone;
}

/** Keep them up to date. One part of the page that is always there does it for all. */
export function useReadSettings() {
  const version = useStore((s) => inputsVersion(s.session!));
  const network = useStore((s) => s.session!.network.id);
  const answered = useNetworkSettings((s) => s.answered);
  // Those of another network must not be shown, not even for a moment.
  useEffect(() => useNetworkSettings.setState({ found: null }), [network]);
  useEffect(() => {
    let isCurrent = true;
    callAction("get_optimization_settings").then(
      (found) => isCurrent && useNetworkSettings.setState({ found }),
      (error) => isCurrent && showError(error),
    );
    return () => {
      isCurrent = false;
    };
  }, [version, answered]);
}
