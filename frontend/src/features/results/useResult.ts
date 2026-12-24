import { useEffect, useState } from "react";
import { callAction, type ActionName, type Arguments } from "../../core/api";
import type { Actions } from "../../core/generated";
import { showError, useStore } from "../../core/store";

/** Call a reading action, and again when the results or its arguments change. */
export function useResult<N extends ActionName>(name: N, ...args: Arguments<N>) {
  const results = useStore((s) => s.results);
  const [data, setData] = useState<Actions[N]["result"] | null>(null);
  useEffect(() => {
    let current = true;
    callAction(name, ...args)
      .then((next) => current && setData(next))
      .catch((error) => current && showError(error));
    return () => {
      current = false;
    };
  }, [name, JSON.stringify(args), results]);
  return data;
}

export const NoResults = "No results yet. Press “Optimize” or ask the agent.";
