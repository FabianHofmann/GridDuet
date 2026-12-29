import { carrierOf } from "../../core/carriers";
import { CATALOGUE, refKey, type Element } from "../../core/catalogue";
import type { Item } from "../../core/generated";
import type { Flow } from "../../core/moment";
import type { Point } from "../../core/places";
import type { Sketch } from "../../core/sketch";
import type { Drawn } from "./arrange";
import { project, unproject } from "./declutter";

/** All branches of one energy carrier that go the same way, drawn as one line. */
export interface Lane {
  path: Point[];
  /** The same for lanes of several carriers that would cover each other. */
  way: string;
  /** Null if it leads from one energy carrier to another. */
  carrier: string | null;
  elements: Element[];
  items: Item[];
  /** Those with a power and a capacity, and whether they go along the path or against it. */
  parts: { item: Item; sign: 1 | -1 }[];
}

export interface Size {
  /** Added up, or null if nothing says it. */
  capacity: number | null;
  /** In pixels. */
  width: number;
  /** Beside the path, in pixels. */
  shift: number;
  /** Whether it has no capacity. */
  isEmpty: boolean;
}

export interface Load {
  /** Along the path, at one moment only. */
  power: number | null;
  loading: number | null;
}

/** In pixels. */
const LEAST = 1.25;
const GAP = 1.5;
/** A smaller share of a capacity is as good as nothing. */
const NOTHING = 1e-3;

const number = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? value : null);

/** What the optimization chose, by type and name, or else what is given. */
function capacityOf(item: Item, capacities: Map<string, number>) {
  const key = CATALOGUE[item.type].capacity;
  return capacities.get(refKey(item)) ?? (key ? number(item.values[key]) : null);
}

const sum = (values: (number | null)[]) => {
  const known = values.filter((value) => value !== null);
  return known.length ? known.reduce((a, b) => a + b, 0) : null;
};

/** Bundle the branches, because dozens can connect the same two places. */
export function bundle(
  { branches }: Drawn,
  { spots }: Sketch,
  /** Those with different marks, such as what the agent adds, stay apart. */
  markOf: (items: Item[]) => string = () => "",
): Lane[] {
  const carriers = new Map(
    spots.map(({ id, element }) => [id, element.type === "Bus" ? carrierOf(element.items[0]!) : null]),
  );
  const lanes = new Map<string, Lane>();
  for (const { from, to, element, path, way } of branches) {
    // A composite is part of the network of the bus at its other end.
    const [one, other] = [carriers.get(from), carriers.get(to)];
    const carrier = (one ?? other) === (other ?? one) ? (one ?? other ?? null) : null;
    const id = [way, carrier ?? "", markOf(element.items)].join("\n");
    const lane = lanes.get(id) ?? { path, way, carrier, elements: [], items: [], parts: [] };
    lanes.set(id, lane);
    if (lane.elements.includes(element)) continue;
    lane.elements.push(element);
    lane.items.push(...element.items);
    // The power of a composite is not known. It can have the name of a branch, but is none.
    if (element.type !== "Composite")
      lane.parts.push({ item: element.items[0]!, sign: path[0]!.join() === lane.path[0]!.join() ? 1 : -1 });
  }
  return [...lanes.values()];
}

/**
 * How wide each lane is, compared with the largest one of its energy carrier, which is
 * `most` pixels wide. Those of several carriers that go the same way are side by side.
 */
export function measure(lanes: Lane[], capacities: Map<string, number>, usual: number, most: number): Map<Lane, Size> {
  const added = new Map(lanes.map((lane) => [lane, sum(lane.parts.map(({ item }) => capacityOf(item, capacities)))]));
  const largest = new Map<string | null, number>();
  for (const [{ carrier }, capacity] of added)
    largest.set(carrier, Math.max(largest.get(carrier) ?? 0, capacity ?? 0));
  const sizes = new Map(
    [...added].map(([lane, capacity]): [Lane, Size] => {
      const limit = largest.get(lane.carrier)!;
      if (capacity === null || limit === 0) return [lane, { capacity, width: usual, shift: 0, isEmpty: false }];
      const width = Math.max(LEAST, (capacity / limit) * most);
      return [lane, { capacity, width, shift: 0, isEmpty: capacity <= NOTHING * limit }];
    }),
  );
  for (const beside of Map.groupBy(lanes.filter(({ carrier }) => carrier !== null), ({ way }) => way).values()) {
    if (beside.length === 1) continue;
    const widths = beside.map((lane) => sizes.get(lane)!.width);
    let at = -(widths.reduce((a, b) => a + b, 0) + GAP * (widths.length - 1)) / 2;
    for (const lane of beside) {
      const size = sizes.get(lane)!;
      // Seen in the direction of the first one, because the others can go the other way round.
      const isTurned = lane.path[0]!.join() !== beside[0]!.path[0]!.join();
      size.shift = (at + size.width / 2) * (isTurned ? -1 : 1);
      at += size.width + GAP;
    }
  }
  return sizes;
}

/** What each lane carries. Its loading is the highest one of its branches with a capacity. */
export function loadsOf(lanes: Lane[], flows: Map<string, Flow>, capacities: Map<string, number>): Map<Lane, Load> {
  return new Map(
    lanes.map((lane) => {
      const parts = lane.parts.map(({ item, sign }) => ({
        sign,
        flow: flows.get(item.name),
        capacity: capacityOf(item, capacities),
      }));
      const whole = sum(parts.map(({ capacity }) => capacity)) ?? 0;
      const loadings = parts.flatMap(({ flow, capacity }) =>
        capacity === null || capacity > NOTHING * whole ? (flow?.loading ?? []) : [],
      );
      const power = sum(parts.map(({ flow, sign }) => (flow?.power == null ? null : flow.power * sign)));
      return [lane, { power, loading: loadings.length ? Math.max(...loadings) : null }];
    }),
  );
}

/** How much of the width the power needs, in pixels. */
export function flowWidth({ capacity, width }: Size, power: number): number {
  if (power === 0) return 0;
  return capacity ? Math.min(width, Math.max(LEAST, (Math.abs(power) / capacity) * width)) : width;
}

/** A path beside another one, in parts of the world. */
export function beside(path: Point[], shift: number): Point[] {
  if (shift === 0) return path;
  const points = path.map((point) => project(...point));
  return points.map(({ x, y }, i) => {
    const [before, after] = [points[Math.max(0, i - 1)]!, points[Math.min(points.length - 1, i + 1)]!];
    const [right, down] = [after.x - before.x, after.y - before.y];
    const length = Math.hypot(right, down) || 1;
    return unproject(x - (down / length) * shift, y + (right / length) * shift);
  });
}

/** For each point of a path: how far along it is, and how long all of it is, in parts of the world. */
export function along(path: Point[]): [number, number][] {
  const points = path.map((point) => project(...point));
  const ways = [0];
  for (let i = 1; i < points.length; i++) {
    const [a, b] = [points[i - 1]!, points[i]!];
    ways.push(ways[i - 1]! + Math.hypot(b.x - a.x, b.y - a.y));
  }
  return ways.map((way) => [way, ways.at(-1)!]);
}

/** Seconds until all arrows are where they were. */
export const LOOP = 60;
/**
 * How fast the arrows move, in pixels per second. This says the loading, as the width says the
 * flow. In steps, so that no arrow jumps when the loop starts again.
 */
export const speedOf = (loading: number | null) => Math.round((5 + 27 * Math.min(1, loading ?? 0.5)) * 2) / 2;
/** From one arrow to the next, in pixels. */
export const GAP_OF_ARROWS = 30;

/** How fast the arrows of a lane are, and how far they were at the start of the loop. */
export interface Pace {
  speed: number;
  start: number;
}

/** Another speed from this second of the loop on, without a jump of the arrows. */
export const paceOf = (before: Pace | undefined, speed: number, second: number): Pace => {
  if (!before) return { speed, start: 0 };
  const start = (before.start + (before.speed - speed) * second) % GAP_OF_ARROWS;
  return { speed, start: start < 0 ? start + GAP_OF_ARROWS : start };
};

/** How far an arrow reaches to each side, in pixels. */
export const arrowSize = (width: number) => 2.4 + width * 0.45;
