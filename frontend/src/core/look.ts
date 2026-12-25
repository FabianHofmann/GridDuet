import { connections, isAttached, isBranch, isBusAttribute } from "./catalogue";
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

/**
 * Tells if the results of a selection include a component. A bus stands for everything at it,
 * as on the server. With null, the selection is the whole network.
 */
export function covers(items: Item[], refs: Ref[] | null): (ref: Ref) => boolean {
  if (!refs) return () => true;
  const keys = new Set(refs.map(refKey));
  const buses = new Set(refs.filter(({ type }) => type === "Bus").map(({ name }) => name));
  if (buses.size > 0)
    for (const item of items)
      if (Object.entries(item.values).some(([key, bus]) => isBusAttribute(key) && buses.has(String(bus))))
        keys.add(refKey(item));
  return (ref) => keys.has(refKey(ref));
}
