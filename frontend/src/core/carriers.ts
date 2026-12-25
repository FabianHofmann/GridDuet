import { connections, isAttached, isBranch, refKey } from "./catalogue";
import type { Item } from "./generated";
import { busesOf } from "./look";
import type { Kinds } from "./preview";

/** What a bus carries. A value that is left out is the default of PyPSA. */
export const carrierOf = (bus: Item) => String(bus.values.carrier ?? "AC");

/** The energy carriers of a network, with the number of their buses. */
export function countCarriers(items: Item[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const item of items)
    if (item.type === "Bus") counts.set(carrierOf(item), (counts.get(carrierOf(item)) ?? 0) + 1);
  return counts;
}

/** What is wanted of what there is, or null for all of it. */
export function resolve(wanted: string[] | null, known: string[]): string[] | null {
  const found = known.filter((carrier) => wanted?.includes(carrier));
  return found.length === 0 || found.length === known.length ? null : found;
}

/**
 * The buses with these carriers, what is at them, and the branches between two of them.
 * What the agent proposes is always drawn, with its buses.
 */
export function withCarriers(items: Item[], carriers: string[] | null, kinds: Kinds): Item[] {
  if (!carriers) return items;
  const wanted = new Set(carriers);
  const isProposed = (item: Item) => kinds.has(refKey(item));
  const buses = new Set(kinds.size ? busesOf(items, items.filter(isProposed)) : []);
  for (const item of items)
    if (item.type === "Bus" && wanted.has(carrierOf(item))) buses.add(item.name);
  return items.filter((item) => {
    if (item.type === "Bus") return buses.has(item.name);
    if (isAttached(item.type)) return buses.has(String(item.values.bus));
    if (!isBranch(item.type)) return true;
    return connections(item).some(({ from, to }) => buses.has(from) && buses.has(to));
  });
}
