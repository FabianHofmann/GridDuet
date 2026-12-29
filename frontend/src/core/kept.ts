import { useState } from "react";
import { useStore } from "./store";

/** What a view remembers of each network while another view or network is open. */
const kept = new Map<string, unknown>();
const keyOf = (name: string, network: number | null) => `${network} ${name}`;

export function recall<T>(name: string, network: number | null): T | undefined {
  return kept.get(keyOf(name, network)) as T | undefined;
}

export const keep = (name: string, network: number | null, value: unknown) =>
  void kept.set(keyOf(name, network), value);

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
