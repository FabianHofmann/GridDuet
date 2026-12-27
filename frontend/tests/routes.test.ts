import assert from "node:assert/strict";
import { test } from "node:test";
import { sketch } from "../src/core/sketch.ts";
import type { Item, Shape, ShapeLayer } from "../src/core/generated.ts";
import { paint } from "../src/features/map/areas.ts";
import { arrange } from "../src/features/map/arrange.ts";
import { connect, middleOf, routesOf } from "../src/features/map/routes.ts";

type Point = [number, number];
const shape = (type: string, name: string, kind: string, coordinates: unknown, value: number | null = null): Shape => ({
  name, label: name, count: 1, value, group: null, tint: 0,
  components: [{ type, name } as Shape["components"][number]],
  geometry: { type: kind, coordinates },
});
const layer = (name: string, refers_to: string, ...shapes: Shape[]): ShapeLayer => ({
  name, refers_to, shapes, total: shapes.length,
});
const item = (type: string, name: string, values: Item["values"]) => ({ type, name, values }) as unknown as Item;
const west: Point = [6, 50], east: Point = [12, 50];

test("a route starts at the first bus, whatever its direction", () => {
  const route: Point[] = [[11.9, 50], [9, 51], [6.1, 50]];
  const way = [west, [6.1, 50], [9, 51], [11.9, 50], east];
  assert.deepEqual(connect(west, [route], east), way);
  assert.deepEqual(connect(west, [route.toReversed()], east), way);
});

test("the parts of a route are put in order", () => {
  const parts: Point[][] = [[[12, 50], [10, 51]], [[8, 51], [10, 51]], [[8, 51], [6, 50]]];
  assert.deepEqual(connect(west, parts, east), [west, [8, 51], [10, 51], east]);
});

test("the arrow is half way along the route", () => {
  const { position, angle } = middleOf([[0, 0], [10, 0], [10, -10], [10, -30]], 0.001)!;
  assert.ok(Math.abs(position[0] - 10) < 1e-9 && position[1] < -9);
  assert.ok(Math.abs(angle + 90) < 1e-6);
  assert.equal(middleOf([west, east], 0.5), null);
  assert.equal(middleOf([west, west], 0), null);
});

const buses = [item("Bus", "west", { x: 6, y: 50 }), item("Bus", "east", { x: 12, y: 50 })];
const ends = { bus0: "west", bus1: "east" };
const draw = (items: Item[], layers: ShapeLayer[]) =>
  arrange(sketch([...buses, ...items], null, new Map(), () => true), routesOf(layers)).branches;

test("only the line with the route follows it, and others keep their place", () => {
  const north = shape("Line", "a", "LineString", [[6, 50], [9, 52], [12, 50]]);
  const lines = ["a", "b", "c"].map((name) => item("Line", name, ends));
  const [a, b] = draw(lines, [layer("routes", "Line", north)]);
  assert.deepEqual(a!.path, [west, [9, 52], east]);
  assert.deepEqual(a!.elements.map(({ name }) => name), ["a"]);
  assert.deepEqual(b!.path, [west, east]);
  assert.deepEqual(b!.elements.map(({ name }) => name).sort(), ["b", "c"]);
  // A link with the same name is something else.
  assert.deepEqual(draw([item("Link", "a", ends)], [layer("routes", "Line", north)])[0]!.path, [west, east]);
});

test("a route is no area, and takes no colours from the zones", () => {
  const square = [[[0, 0], [1, 0], [1, 1], [0, 0]]];
  const zone = layer("zone", "Bus", shape("Bus", "west", "Polygon", square, 5));
  const names = ["a", "b", "c"];
  const routes = layer("routes", "Line", ...names.map((name) => shape("Line", name, "LineString", [west, east], 9)));
  const { areas, scale } = paint([zone, routes], [zone, routes], "price");
  assert.deepEqual(areas.map(({ shape }) => shape.label), ["west"]);
  assert.ok(areas[0]!.fill);
  assert.deepEqual([scale!.low, scale!.high], [5, 5]);
});
