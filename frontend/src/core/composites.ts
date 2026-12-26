import { busesAt } from "./catalogue";
import type { Item } from "./generated";

const known = new WeakMap<Item[], Map<string, Item[]>>();

/** The parts of each composite. */
export function partsByComposite(items: Item[]): Map<string, Item[]> {
  let parts = known.get(items);
  if (!parts) {
    parts = Map.groupBy(
      items.filter((item) => item.composite),
      (item) => item.composite!,
    );
    known.set(items, parts);
  }
  return parts;
}

/** The buses that a composite is connected to, without those that are parts of it. */
export function busesAround(parts: Item[]): string[] {
  const inside = new Set(parts.filter(({ type }) => type === "Bus").map(({ name }) => name));
  return [...new Set(parts.flatMap(busesAt))].filter((bus) => !inside.has(bus));
}
