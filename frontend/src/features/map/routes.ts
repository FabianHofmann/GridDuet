import { CATALOGUE, isBranch, refKey, type Element } from "../../core/catalogue";
import type { ComponentType, Shape, ShapeLayer } from "../../core/generated";
import type { Point } from "../../core/places";
import { project, unproject } from "./declutter";

interface Lines {
  type: string;
  coordinates: unknown;
}

/** Whether a shape of a layer says where a line or link runs. It is then no area, even if the
    network does not have this line. */
export const isRoute = (refersTo: string | null, { geometry }: Shape) =>
  refersTo !== null &&
  refersTo in CATALOGUE &&
  isBranch(refersTo as ComponentType) &&
  /^(Multi)?LineString$/.test(String(geometry?.type));

/** Where the lines and links run, by type and name, in one or more parts. The first layer wins. */
export type Routes = Map<string, Point[][]>;
export function routesOf(layers: ShapeLayer[]): Routes {
  const found: Routes = new Map();
  for (const { refers_to, shapes } of layers) {
    const own: Routes = new Map();
    for (const shape of shapes) {
      const [branch] = shape.components;
      if (!branch || !isRoute(refers_to, shape)) continue;
      const { type, coordinates } = shape.geometry as unknown as Lines;
      const parts = (type === "LineString" ? [coordinates] : coordinates) as Point[][];
      const key = refKey(branch);
      own.set(key, [...(own.get(key) ?? []), ...parts.filter(({ length }) => length > 1)]);
    }
    for (const [key, parts] of own) if (parts.length && !found.has(key)) found.set(key, parts);
  }
  return found;
}

export const routeOf = (routes: Routes, { type, name }: Element) => routes.get(refKey({ type, name }));

const apart = ([ax, ay]: Point, [bx, by]: Point) => {
  // A degree of longitude is shorter in the north.
  const scale = Math.cos((ay * Math.PI) / 180);
  return Math.hypot((ax - bx) * scale, ay - by);
};

/** How much a gap counts, compared to the same length along a route: much more than any detour. */
const GAP = 1000;

/**
 * The way from one bus to the other along the parts of a route, whatever their order and
 * direction. It is the shortest one with few gaps, so it leaves out a second circuit or a
 * branch, and is straight if the route is somewhere else.
 */
export function connect(from: Point, parts: Point[][], to: Point): Point[] {
  // Both ends of each part next to each other, and then the buses.
  const nodes = [...parts.flatMap((part) => [part[0]!, part.at(-1)!]), from, to];
  const [first, last] = [nodes.length - 2, nodes.length - 1];
  const lengths = parts.map((part) => part.reduce((sum, point, i) => sum + (i ? apart(part[i - 1]!, point) : 0), 0));
  const costs = nodes.map((_, i) => (i === first ? 0 : Infinity));
  const before = nodes.map(() => -1);
  const open = new Set(nodes.keys());
  while (open.has(last)) {
    const here = [...open].reduce((a, b) => (costs[b]! < costs[a]! ? b : a));
    open.delete(here);
    for (const next of open) {
      const isPart = here < first && next === (here ^ 1);
      const step = isPart ? lengths[here >> 1]! : GAP * apart(nodes[here]!, nodes[next]!);
      if (costs[here]! + step >= costs[next]!) continue;
      costs[next] = costs[here]! + step;
      before[next] = here;
    }
  }
  const path: Point[] = [to];
  for (let here = last; here !== first; here = before[here]!) {
    const next = before[here]!;
    const isPart = here < first && next === (here ^ 1);
    // Backwards, from the end of the way.
    if (isPart) path.push(...(here % 2 ? parts[here >> 1]!.toReversed() : parts[here >> 1]!));
    path.push(nodes[next]!);
  }
  return clean(path.reverse());
}

/** The same for two ways between the same places, also if one is the reverse of the other. */
export function wayOf(path: Point[]): string {
  const ends = [path[0]!.join(), path.at(-1)!.join()].sort().join(" ");
  if (path.length === 2) return ends;
  // Always from the same end, because the order changes the last digits of a sum.
  const points = ends.startsWith(path[0]!.join()) ? path : path.toReversed();
  // Quicker than all points as text, for thousands of lines.
  const sums = [0, 1].map((axis) => points.reduce((sum, point) => sum + point[axis]!, 0).toFixed(6));
  return [ends, path.length, ...sums].join(" ");
}

/** Without the same point twice in a row. */
const clean = (path: Point[]) => path.filter((point, i) => i === 0 || point.join() !== path[i - 1]!.join());

/** The place half way along a path, and the angle there. Null if it is shorter than `least`, in
    parts of the world. */
export function middleOf(path: Point[], least: number): { position: Point; angle: number } | null {
  const points = path.map((point) => project(...point));
  const lengths = [0];
  for (let i = 1; i < points.length; i++) {
    const [a, b] = [points[i - 1]!, points[i]!];
    lengths.push(lengths[i - 1]! + Math.hypot(b.x - a.x, b.y - a.y));
  }
  const whole = lengths.at(-1)!;
  if (whole === 0 || whole < least) return null;
  const at = (length: number) => {
    const i = Math.max(1, lengths.findIndex((each) => each >= length));
    const [a, b] = [points[i - 1]!, points[i]!];
    const share = (length - lengths[i - 1]!) / (lengths[i]! - lengths[i - 1]! || 1);
    return { x: a.x + (b.x - a.x) * share, y: a.y + (b.y - a.y) * share };
  };
  // The general direction, because a route can have small bends.
  const [before, middle, after] = [at((whole - least) / 2), at(whole / 2), at((whole + least) / 2)];
  const angle = (Math.atan2(before.y - after.y, after.x - before.x) * 180) / Math.PI;
  return { position: unproject(middle.x, middle.y), angle };
}
