import { useEffect } from "react";
import { create } from "zustand";
import { callAction } from "../../core/api";
import type { OptimizationSettings, SetOptimizationSettingsArgs, Settings } from "../../core/generated";
import { attempt, inputsVersion, showError, useStore } from "../../core/store";

/** The arguments of the optimization that the shown network has. */
export const useNetworkSettings = create<{ found: OptimizationSettings | null }>(() => ({
  found: null,
}));

let before: Promise<unknown> = Promise.resolve();

/**
 * Change them. One change waits for the one before it and starts from what that has left,
 * because some arguments have several parts, such as both ends of the snapshots.
 */
export function change(
  make: SetOptimizationSettingsArgs | ((now: Settings) => SetOptimizationSettingsArgs),
): Promise<boolean> {
  const done = attempt(async () => {
    await before;
    const { settings } = await callAction("get_optimization_settings");
    const given = typeof make === "function" ? make(settings) : make;
    const found = await callAction("set_optimization_settings", given);
    useNetworkSettings.setState({ found });
  });
  before = done;
  return done;
}

/** Keep them up to date. One part of the page that is always there does it for all. */
export function useReadSettings() {
  const version = useStore((s) => inputsVersion(s.session!));
  const network = useStore((s) => s.session!.network.id);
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
  }, [version]);
}
