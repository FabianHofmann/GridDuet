import { layerColor, scaleArea, scaleBalance, tintOf, type Rgb } from "../../core/colors";
import type { Shape, ShapeLayer } from "../../core/generated";
import type { Point } from "../../core/places";
import type { ShapeColors } from "../../core/shapes";
import { isRoute } from "./routes";

type Ring = Point[];
interface Geometry {
  type: string;
  coordinates: unknown;
}
/** A shape as the map draws it. */
export interface Area {
  type: "Feature";
  geometry: Geometry;
  shape: Shape;
  /** What it stands for, such as `Bus` or `country`. */
  refersTo: string | null;
  value: number | null;
  /** Without one, only its border is drawn. */
  fill: [...Rgb, number] | null;
  border: Rgb;
  /** West, south, east and north. */
  box: [number, number, number, number];
}

export interface Scale {
  low: number;
  high: number;
  /** Negative and positive values have different colours, on both sides of zero. */
  isBalance: boolean;
}

/** How much of the map below is hidden, out of 255. */
const ALPHA = { layer: 45, shape: 100, metric: 185 };

const finite = (value: Shape["value"]) => (typeof value === "number" ? value : null);

/** The mean price at the buses of a shape, at a moment that is shown. */
export function priceOf(shape: Shape, prices: Map<string, number | null>): number | null {
  const found = shape.components.flatMap(({ type, name }) => (type === "Bus" ? (prices.get(name) ?? []) : []));
  return found.length ? found.reduce((a, b) => a + b, 0) / found.length : null;
}

/** What the most different shapes stand for. These are the smallest, such as zones in countries. */
function finest(layers: ShapeLayer[], counts: (shape: Shape) => boolean): string | null | undefined {
  const labels = new Map<string | null, Set<string>>();
  for (const { refers_to, shapes } of layers)
    for (const shape of shapes)
      if (counts(shape)) labels.set(refers_to, (labels.get(refers_to) ?? new Set()).add(shape.label));
  return [...labels].sort(([, a], [, b]) => b.size - a.size)[0]?.[0];
}

/** The areas of the drawn layers without routes, the largest first, and what their colours mean. */
export function paint(
  all: ShapeLayer[],
  drawn: ShapeLayer[],
  colors: ShapeColors,
  valueOf: (shape: Shape) => number | null = ({ value }) => finite(value),
): { areas: Area[]; scale: Scale | null } {
  const isMetric = colors !== "layer" && colors !== "shape";
  const areaLayers = drawn.map((layer) => ({
    ...layer,
    shapes: layer.shapes.filter((shape) => !isRoute(layer.refers_to, shape)),
  }));
  // Colours on top of each other would mix to one that means something else.
  const filled =
    colors === "layer"
      ? undefined
      : finest(areaLayers, (shape) => !isMetric || valueOf(shape) !== null);
  const isFilled = ({ refers_to }: ShapeLayer) => colors === "layer" || refers_to === filled;
  const values = isMetric
    ? areaLayers.filter(isFilled).flatMap(({ shapes }) => shapes.flatMap((shape) => valueOf(shape) ?? []))
    : [];
  const low = values.reduce((a, b) => Math.min(a, b), Infinity);
  const high = values.reduce((a, b) => Math.max(a, b), -Infinity);
  const scale = values.length ? { low, high, isBalance: low < 0 && high > 0 } : null;

  const areas = drawn.flatMap((layer) => {
    const color = layerColor(all.indexOf(layer));
    return layer.shapes.flatMap((shape): Area[] => {
      if (!shape.geometry || isRoute(layer.refers_to, shape)) return [];
      const geometry = shape.geometry as unknown as Geometry;
      const value = isMetric && isFilled(layer) ? valueOf(shape) : null;
      const fill = (): Area["fill"] => {
        if (!isFilled(layer)) return null;
        if (colors === "layer") return [...color, ALPHA.layer];
        if (colors === "shape") return [...tintOf(shape.tint), ALPHA.shape];
        return value === null ? null : [...colorOf(value, scale!), ALPHA.metric];
      };
      const box = boxOf(geometry);
      return [{ type: "Feature", geometry, shape, refersTo: layer.refers_to, value, fill: fill(), border: color, box }];
    });
  });
  const size = ({ box: [west, south, east, north] }: Area) => (east - west) * (north - south);
  return { areas: areas.sort((a, b) => size(b) - size(a)), scale };
}

function colorOf(value: number, { low, high, isBalance }: Scale): Rgb {
  if (isBalance) return scaleBalance(value / Math.max(-low, high));
  // Equal prices differ by what the solver rounds.
  const isEven = high - low <= 1e-6 * Math.max(Math.abs(low), Math.abs(high));
  return scaleArea(isEven ? 0.5 : (value - low) / (high - low));
}

function boxOf({ coordinates }: Geometry): Area["box"] {
  const box: Area["box"] = [Infinity, Infinity, -Infinity, -Infinity];
  const visit = (part: unknown) => {
    if (!Array.isArray(part)) return;
    if (typeof part[0] !== "number") return part.forEach(visit);
    const [x, y] = part as Point;
    box[0] = Math.min(box[0], x);
    box[1] = Math.min(box[1], y);
    box[2] = Math.max(box[2], x);
    box[3] = Math.max(box[3], y);
  };
  visit(coordinates);
  return box;
}

/** Whether a line to the right of the point crosses the ring an odd number of times. */
function isInRing([x, y]: Point, ring: Ring) {
  let isInside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [[ax, ay], [bx, by]] = [ring[i]!, ring[j]!];
    if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) isInside = !isInside;
  }
  return isInside;
}

function contains({ geometry: { type, coordinates }, box }: Area, point: Point) {
  const [x, y] = point;
  if (x < box[0] || y < box[1] || x > box[2] || y > box[3]) return false;
  const polygons = (type === "Polygon" ? [coordinates] : type === "MultiPolygon" ? coordinates : []) as Ring[][];
  // The first ring is the border, and the others are holes.
  return polygons.some(([border, ...holes]) => border && isInRing(point, border) && !holes.some((hole) => isInRing(point, hole)));
}

/** The smallest area at a point that stands for something. */
export const areaAt = (areas: Area[], point: Point) =>
  areas.findLast((area) => area.shape.components.length > 0 && contains(area, point));
