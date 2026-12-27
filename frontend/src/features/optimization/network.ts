import { useEffect } from "react";
import { create } from "zustand";
import { callAction } from "../../core/api";
import type { OptimizationSettings } from "../../core/generated";
import { inputsVersion, showError, useStore } from "../../core/store";

/** The arguments of the optimization that the shown network has. */
export const useNetworkSettings = create<{ found: OptimizationSettings | null }>(() => ({
  found: null,
}));

/** Keep them up to date. One part of the page that is always there does it for all. */
export function useReadSettings() {
  const version = useStore((s) => inputsVersion(s.session!));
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
