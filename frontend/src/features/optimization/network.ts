import { useEffect } from "react";
import { create } from "zustand";
import { callAction } from "../../core/api";
import type { OptimizationSettings, SetOptimizationSettingsArgs } from "../../core/generated";
import { attempt, inputsVersion, showError, useStore } from "../../core/store";

/** The arguments of the optimization that the shown network has. */
export const useNetworkSettings = create<{ found: OptimizationSettings | null }>(() => ({
  found: null,
}));

/** Change some of them. The answer has what the server made of it, or is null if it refuses. */
export async function change(
  given: SetOptimizationSettingsArgs,
): Promise<OptimizationSettings | null> {
  const shown = () => useStore.getState().session!.network.id;
  const network = shown();
  let found: OptimizationSettings | null = null;
  await attempt(async () => {
    found = await callAction("set_optimization_settings", given);
    // At once, because an undo can come before they are read again. Each field starts
    // again with a new value, so it would keep what was typed.
    if (shown() === network) useNetworkSettings.setState({ found });
  });
  return found;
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
