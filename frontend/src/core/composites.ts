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
