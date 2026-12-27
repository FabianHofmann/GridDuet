/** Which energy carriers stand out in a drawing, and what belongs to their network. */
import { carrierOf, countCarriers } from "./carriers";
import { asElement, busesAt, connections, isBranch, refKey } from "./catalogue";
import type { Item, Ref, SelectedGroup } from "./generated";
import { busesOf } from "./look";
import type { Kinds } from "./preview";
import { sketch, type Sketch } from "./sketch";

/** With more energy carriers than this, everything at once is hard to read. */
export const FEW = 3;

/**
 * The energy carriers that the selection is about, whose network then stands out. Null if
 * it is about none, or about too many. In a network with few of them, only those that are
 * selected themselves count, because the rest of the network is easy to see there.
 */
export function focusOf(
  items: Item[],
  selection: Ref[],
  groups: SelectedGroup[],
  singles: Ref[],
  drawn: string[] | null,
): string[] | null {
  const known = countCarriers(items);
  const picked = groups.flatMap(({ group, label }) => (group === "bus_carrier" && known.has(label) ? [label] : []));
  const isOnlyCarriers = picked.length === groups.length && singles.length === 0;
  if (picked.length && isOnlyCarriers) return picked;
  const isMany = known.size > FEW;
  const others = isOnlyCarriers || !isMany ? [] : carriersAt(items, picked.length ? singles : selection);
  const found = [...new Set([...picked, ...others])];
  if (found.length && others.length <= FEW) return found;
  // A choice of what to draw is as good as a selection.
  return drawn && drawn.length <= FEW ? drawn : null;
}

/** The energy carriers of the buses of these. */
function carriersAt(items: Item[], refs: Ref[]): string[] {
  const buses = new Set(busesOf(items, refs));
  return [...countCarriers(items.filter(({ type, name }) => type === "Bus" && buses.has(name))).keys()];
}

/**
 * The network of some energy carriers. What connects one of their buses with another
 * carrier is drawn at this bus, as something that makes or uses what the bus carries.
 */
export function networkOf(
  items: Item[],
  carriers: string[],
  kinds: Kinds,
  isFolded: (composite: string) => boolean,
): Sketch {
  const found = sketch(items, carriers, kinds, isFolded);
  const drawn = new Set(found.items.map(refKey));
  const at = new Map(found.at);
  const ids = new Set(found.spots.map(({ id }) => id));
  for (const item of items) {
    if (!isBranch(item.type) || drawn.has(refKey(item))) continue;
    // A part of a folded composite is inside of it.
    if (item.composite !== undefined && found.folded.has(item.composite)) continue;
    const spot = busesAt(item).map(found.spotOf).find((id) => id !== undefined && ids.has(id));
    if (spot !== undefined) at.set(spot, [...at.get(spot)!, asElement(item)]);
  }
  return { ...found, at };
}

/** The energy carriers that something moves from one of their buses to another. */
export function movedCarriers(items: Item[]): string[] {
  const at = new Map(items.flatMap((item) => (item.type === "Bus" ? [[item.name, carrierOf(item)] as const] : [])));
  const moved = new Set<string>();
  for (const item of items) {
    if (!isBranch(item.type)) continue;
    for (const { from, to } of connections(item)) {
      const carrier = at.get(from);
      if (carrier !== undefined && from !== to && carrier === at.get(to)) moved.add(carrier);
    }
  }
  return [...moved];
}
