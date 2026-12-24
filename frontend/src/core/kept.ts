import { useState } from "react";
import { useStore } from "./store";

/** What a view remembers while another one is open. It is gone with its network. */
const kept = new Map<string, { network: number | null; value: unknown }>();

export function recall<T>(name: string, network: number | null): T | undefined {
  const found = kept.get(name);
  return found && found.network === network ? (found.value as T) : undefined;
}

export const keep = (name: string, network: number | null, value: unknown) =>
  void kept.set(name, { network, value });

/** Like `useState`, for a component that starts anew with each network. */
export function useKept<T>(name: string, start: T) {
  const network = useStore((s) => s.session!.network.id);
  const [value, setValue] = useState(() => recall<T>(name, network) ?? start);
  const set = (next: T) => {
    keep(name, network, next);
    setValue(next);
  };
  return [value, set] as const;
}
