/** Which energy carriers stand out in a drawing, and what belongs to their network. */
import { carrierOf, countCarriers } from "./carriers";
import { asElement, busesAt, connections, isBranch, refKey } from "./catalogue";
import type { Item, Ref, SelectedGroup } from "./generated";
import type { Kinds } from "./preview";
import { sketch, type Sketch } from "./sketch";

/** With more energy carriers than this, everything at once is hard to read. */
export const FEW = 3;

/**
 * The energy carriers that the selection is about, whose network then stands out. Null if
 * it is about none, or about too many. In a network with few of them, only those that are
 * selected themselves count, because the rest of the network is easy to see there. Those
 * that the user has chosen not to draw never count.
 */
export function focusOf(
  items: Item[],
  selection: Ref[],
  groups: SelectedGroup[],
  drawn: string[] | null,
): string[] | null {
  const known = countCarriers(items);
  const isDrawn = (carrier: string) => !drawn || drawn.includes(carrier);
  // A choice of what to draw is as good as a selection.
  const chosen = drawn && drawn.length <= FEW ? drawn : null;
  const picked = groups.flatMap(({ group, label }) =>
    group === "bus_carrier" && known.has(label) && isDrawn(label) ? [label] : [],
  );
  if (picked.length === 0 && known.size <= FEW) return chosen;
  const others = carriersBeside(items, selection, picked).filter(isDrawn);
  const found = [...picked, ...others];
  return found.length && others.length <= FEW ? found : chosen;
}

/** The energy carriers of what is not in the network of the ones that are `picked`. */
function carriersBeside(items: Item[], refs: Ref[], picked: string[]): string[] {
  const at = carrierByBus(items);
  const wanted = new Set(refs.map(refKey));
  const found = new Set<string>();
  for (const item of items) {
    if (!wanted.has(refKey(item))) continue;
    const own = (item.type === "Bus" ? [item.name] : busesAt(item)).flatMap((bus) => at.get(bus) ?? []);
    if (!own.some((carrier) => picked.includes(carrier))) for (const carrier of own) found.add(carrier);
  }
  return [...found];
}

const carrierByBus = (items: Item[]) =>
  new Map(items.flatMap((item) => (item.type === "Bus" ? [[item.name, carrierOf(item)] as const] : [])));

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
  const at = new Map([...found.at].map(([id, elements]) => [id, [...elements]]));
  const ids = new Set(found.spots.map(({ id }) => id));
  for (const item of items) {
    if (!isBranch(item.type) || drawn.has(refKey(item))) continue;
    // A part of a folded composite is inside of it.
    if (item.composite !== undefined && found.folded.has(item.composite)) continue;
    const spot = busesAt(item).map(found.spotOf).find((id) => id !== undefined && ids.has(id));
    if (spot !== undefined) at.get(spot)!.push(asElement(item));
  }
  return { ...found, at };
}

/** The energy carriers that something moves from one of their buses to another. */
export function movedCarriers(items: Item[]): string[] {
  const at = carrierByBus(items);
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
