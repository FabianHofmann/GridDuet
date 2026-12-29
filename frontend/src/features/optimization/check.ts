import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import type { NetworkCheck } from "../../core/generated";
import { inputsVersion, showError, useStore } from "../../core/store";

/** What stands out in the network, and what the last run made of its limits. */
export function useCheck(): NetworkCheck | null {
  const version = useStore((s) => `${inputsVersion(s.session!)}/${s.session!.results?.id}/${s.session!.results?.outdated}`);
  const [found, setFound] = useState<NetworkCheck | null>(null);
  useEffect(() => {
    let isCurrent = true;
    callAction("check_network").then((next) => isCurrent && setFound(next), showError);
    return () => {
      isCurrent = false;
    };
  }, [version]);
  return found;
}
