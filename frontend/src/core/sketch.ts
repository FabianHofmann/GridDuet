import { withCarriers } from "./carriers";
import {
  asElement,
  busesAt,
  connections,
  isAttached,
  isBranch,
  refKey,
  type Connection,
  type Element,
} from "./catalogue";
import { busesAround, partsByComposite } from "./composites";
import type { Item, Ref } from "./generated";
import type { Kind, Kinds } from "./preview";

/** A bus, or a composite that is drawn as an element of its own. */
export interface Spot {
  /** The name of a bus. */
  id: string;
  element: Element;
  /** For a composite: the spots of the buses that it is connected to. */
  around: string[];
}

/** An open composite with buses inside. */
export interface Frame {
  id: string;
  element: Element;
  /** The names of its buses. */
  inside: string[];
  /** Not if only its inside is drawn, because of the energy carriers that are chosen. */
  canFold: boolean;
}

/** What a drawing shows, without any places yet. */
export interface Sketch {
  spots: Spot[];
  /** What is at each spot, by its id. */
  at: Map<string, Element[]>;
  /** The branches between two spots, and what connects a composite with its buses. */
  links: Connection[];
  frames: Frame[];
  /** The composites that are one element. */
  folded: Set<string>;
  /** Everything that is drawn, also what is inside of these. */
  items: Item[];
  /** Where a bus is drawn, which can be inside a composite. */
  spotOf: (bus: string) => string | undefined;
}

export const compositeId = (name: string) => refKey({ type: "Composite", name });

/**
 * The network as the map and the schematic draw it. A folded composite is one element: at
 * its bus if it is connected to only one, and else a spot of its own. Nothing else is
 * hidden with it. What is connected to a bus inside is drawn as connected to the composite.
 */
export function sketch(
  all: Item[],
  carriers: string[] | null,
  kinds: Kinds,
  isFolded: (composite: string) => boolean,
): Sketch {
  const drawn = withCarriers(all, carriers, kinds);
  const drawnBuses = new Set(drawn.filter(({ type }) => type === "Bus").map(({ name }) => name));

  /** The composites to fold, with the drawn buses outside that they are connected to. */
  const outside = new Map<string, string[]>();
  const foldable = new Set<string>();
  const owner = new Map<string, string>();
  const composites = partsByComposite(all);
  const drawnKeys = carriers && new Set(drawn.map(refKey));
  for (const [name, parts] of composites) {
    const buses = busesAround(parts);
    const seen = buses.filter((bus) => drawnBuses.has(bus));
    // Like a link, it needs two of its buses. If only what is inside is wanted, it is open.
    const isDrawn = buses.length
      ? seen.length >= Math.min(2, buses.length)
      : !drawnKeys || parts.some((part) => drawnKeys.has(refKey(part)));
    if (!isDrawn) continue;
    foldable.add(name);
    if (!isFolded(name)) continue;
    outside.set(name, seen);
    for (const part of parts) if (part.type === "Bus") owner.set(part.name, name);
  }

  const isHidden = (item: Item) => item.composite !== undefined && outside.has(item.composite);
  const rest = drawn.filter((item) => !isHidden(item));
  // Something else at a bus inside needs the composite as a spot to be drawn at.
  const hosts = new Set<string>();
  for (const item of rest) for (const bus of busesAt(item)) hosts.add(owner.get(bus) ?? "");
  for (const buses of outside.values()) for (const bus of buses) hosts.add(owner.get(bus) ?? "");

  const spots: Spot[] = [];
  const at = new Map<string, Element[]>();
  const links: Connection[] = [];
  const known = new Set<string>();
  const add = (spot: Spot) => {
    spots.push(spot);
    known.add(spot.id);
    at.set(spot.id, []);
  };
  for (const item of rest) if (item.type === "Bus") add({ id: item.name, element: asElement(item), around: [] });
  const spotOf = (bus: string) => {
    const name = owner.get(bus);
    const id = name === undefined ? bus : compositeId(name);
    return known.has(id) ? id : undefined;
  };
  const elementOf = (name: string): Element => {
    const items = composites.get(name)!;
    return { type: "Composite", name, items, kind: items[0]!.composite_type! };
  };
  const elements = [...outside].map(([name, buses]) => ({
    buses,
    isSpot: buses.length !== 1 || hosts.has(name),
    element: elementOf(name),
  }));
  for (const { element, isSpot } of elements)
    if (isSpot) add({ id: compositeId(element.name), element, around: [] });
  const byId = new Map(spots.map((spot) => [spot.id, spot]));
  for (const item of rest) {
    if (isAttached(item.type)) at.get(spotOf(String(item.values.bus)) ?? "")?.push(asElement(item));
    else if (isBranch(item.type))
      for (const { id, element, from, to } of connections(item)) {
        const ends = [spotOf(from), spotOf(to)] as const;
        if (!ends[0] || !ends[1]) continue;
        if (ends[0] !== ends[1]) links.push({ id, element, from: ends[0], to: ends[1] });
        // Both of its buses are inside the same composite.
        else if (!at.get(ends[0])!.includes(element)) at.get(ends[0])!.push(element);
      }
  }
  for (const { element, buses, isSpot } of elements) {
    const around = [...new Set(buses.flatMap((bus) => spotOf(bus) ?? []))];
    const id = compositeId(element.name);
    if (!isSpot) at.get(around[0]!)?.push(element);
    else {
      byId.get(id)!.around = around;
      for (const other of around) {
        // From where its links start, through it, to where they end.
        const isSource = element.items.some(({ values }) => spotOf(String(values.bus0)) === other);
        const [from, to] = isSource ? [other, id] : [id, other];
        links.push({ id: `${id}/${other}`, element, from, to });
      }
    }
  }

  const frames = [...composites].flatMap(([name, parts]) => {
    if (outside.has(name)) return [];
    const inside = parts.flatMap(({ type, name }) => (type === "Bus" && drawnBuses.has(name) ? name : []));
    return inside.length ? [{ id: compositeId(name), element: elementOf(name), inside, canFold: foldable.has(name) }] : [];
  });
  const hidden = [...outside.keys()].flatMap((name) => composites.get(name)!);
  return { spots, at, links, frames, folded: new Set(outside.keys()), items: [...rest, ...hidden], spotOf };
}

/** What the agent proposes for all of these. If it is not the same, they change. */
export function kindOf(items: Ref[], kinds: Kinds): Kind | undefined {
  if (kinds.size === 0) return undefined;
  const found = new Set(items.map((item) => kinds.get(refKey(item))));
  return found.size === 1 ? [...found][0] : "changed";
}
