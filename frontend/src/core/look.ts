import { connections, isAttached, isBranch } from "./catalogue";
import type { Item, Ref } from "./generated";
import { refKey } from "./preview";

/** The names of the buses where these components are. */
export function busesOf(items: Item[], refs: Ref[]): string[] {
  const wanted = new Set(refs.map(refKey));
  const names = items
    .filter((item) => wanted.has(refKey(item)))
    .flatMap((item) => {
      if (item.type === "Bus") return [item.name];
      if (isAttached(item.type)) return [String(item.values.bus)];
      return isBranch(item.type) ? connections(item).flatMap(({ from, to }) => [from, to]) : [];
    });
  return [...new Set(names)];
}
