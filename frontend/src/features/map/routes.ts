import { isBranch, refKey, type Element } from "../../core/catalogue";
import type { Shape, ShapeLayer } from "../../core/generated";
import type { Point } from "../../core/places";
import { project, unproject } from "./declutter";

interface Lines {
  type: string;
  coordinates: unknown;
}

/** Whether a shape says where a line or link runs. It is then drawn as this line, and not as an area. */
export const isRoute = ({ components: [first], geometry }: Shape) =>
  first !== undefined && isBranch(first.type) && /^(Multi)?LineString$/.test(String(geometry?.type));

/** Where the lines and links run, by type and name, in one or more parts. The first layer wins. */
export type Routes = Map<string, Point[][]>;
export function routesOf(layers: ShapeLayer[]): Routes {
  const found: Routes = new Map();
  for (const { shapes } of layers) {
    const own: Routes = new Map();
    for (const shape of shapes.filter(isRoute)) {
      const { type, coordinates } = shape.geometry as unknown as Lines;
      const parts = (type === "LineString" ? [coordinates] : coordinates) as Point[][];
      const key = refKey(shape.components[0]!);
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

/** The way from one bus to the other, whatever the order and direction of its parts. */
export function connect(from: Point, parts: Point[][], to: Point): Point[] {
  const ends = parts.flatMap((part) => [part[0]!, part.at(-1)!]);
  const nearest = (point: Point) => Math.min(...ends.map((end) => apart(point, end)));
  // A single part can start and end near the same bus, so both of its ends count.
  const [only] = parts as [Point[]];
  if (parts.length === 1) {
    const [start, end] = [only[0]!, only.at(-1)!];
    const isForward = apart(from, start) + apart(end, to) <= apart(from, end) + apart(start, to);
    return clean([from, ...(isForward ? only : only.toReversed()), to]);
  }
  // From the bus that the route touches, so that the first part is a certain one.
  if (nearest(to) < nearest(from)) return connect(to, parts, from).reverse();
  const path = [from];
  const left = [...parts];
  while (left.length) {
    const here = path.at(-1)!;
    let [best, least, isForward] = [0, Infinity, true];
    left.forEach((part, i) => {
      for (const forward of [true, false]) {
        const distance = apart(here, forward ? part[0]! : part.at(-1)!);
        if (distance < least) [best, least, isForward] = [i, distance, forward];
      }
    });
    const [part] = left.splice(best, 1) as [Point[]];
    path.push(...(isForward ? part : part.toReversed()));
  }
  return clean([...path, to]);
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
