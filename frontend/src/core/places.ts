import type { Item } from "./generated";
import type { Spot } from "./sketch";

export type Point = [number, number];

export interface Places {
  /** Where the buses and the composites are. */
  points: Map<string, Point>;
  /** The composites that share one place with a neighbour, and which one that is. */
  beside: Map<string, string>;
}

export const coordinatesOf = ({ values }: Item): Point => [Number(values.x ?? 0), Number(values.y ?? 0)];

/** A map needs degrees. Some networks have metres, or nothing. */
export const isLocated = ({ values: { x, y } }: Item) =>
  (x !== undefined || y !== undefined) &&
  [x ?? 0, y ?? 0].every((value) => typeof value === "number") &&
  x !== null &&
  y !== null &&
  Math.abs(Number(x ?? 0)) <= 180 &&
  Math.abs(Number(y ?? 0)) <= 90;

/** Whether a map would show nothing of the network, because no bus has a place there. */
export function isOffTheMap(items: Item[]) {
  const buses = items.filter(({ type }) => type === "Bus");
  return buses.length > 0 && !buses.some(isLocated);
}

const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;

/**
 * Where the buses and the composites are. A composite has no coordinates: it is between
 * its neighbours. These can be composites, too, which then need a place first.
 */
export function locate(spots: Spot[], pointOf: (bus: Item) => Point | undefined): Places {
  const points = new Map<string, Point>();
  const beside = new Map<string, string>();
  let waiting: Spot[] = [];
  for (const spot of spots) {
    const point = spot.element.type === "Bus" ? pointOf(spot.element.items[0]!) : undefined;
    if (point) points.set(spot.id, point);
    else if (spot.element.type !== "Bus") waiting.push(spot);
  }
  const isPlaced = (id: string) => points.has(id);
  const insideOf = (spot: Spot): Point | undefined => {
    for (const item of spot.element.items) {
      const point = item.type === "Bus" ? pointOf(item) : undefined;
      if (point) return point;
    }
  };
  while (waiting.length) {
    // Those with places for all neighbours come first, then what is known has to do.
    const ready =
      [
        ({ around }: Spot) => around.length > 0 && around.every(isPlaced),
        ({ around }: Spot) => around.some(isPlaced),
        (spot: Spot) => insideOf(spot) !== undefined,
      ]
        .map((isReady) => waiting.filter(isReady))
        .find((found) => found.length > 0) ?? [];
    if (ready.length === 0) break;
    const found = ready.map((spot): [string, Point] => {
      const known = spot.around.filter(isPlaced);
      const places = [...new Map(known.map((id) => [points.get(id)!.join(), points.get(id)!])).values()];
      if (places.length === 0) return [spot.id, insideOf(spot)!];
      if (places.length === 1) beside.set(spot.id, known[0]!);
      return [spot.id, places.length === 1 ? places[0]! : [mean(places.map(([x]) => x)), mean(places.map(([, y]) => y))]];
    });
    for (const [id, point] of found) points.set(id, point);
    waiting = waiting.filter(({ id }) => !points.has(id));
  }
  return { points, beside };
}
