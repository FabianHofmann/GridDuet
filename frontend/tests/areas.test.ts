import assert from "node:assert/strict";
import { test } from "node:test";
import type { Shape, ShapeLayer } from "../src/core/generated.ts";
import { areaAt, paint, priceOf } from "../src/features/map/areas.ts";

const square = (west: number, south: number, size: number) => [
  [west, south], [west + size, south], [west + size, south + size], [west, south + size], [west, south],
];
const shape = (label: string, coordinates: unknown, value: Shape["value"] = null, type = "Polygon"): Shape => ({
  name: label, label, count: 1, value, components: [{ type: "Bus", name: label }], group: null, tint: 0,
  geometry: { type, coordinates },
});
const layer = (name: string, refers_to: string | null, ...shapes: Shape[]): ShapeLayer => ({
  name, refers_to, shapes, total: shapes.length,
});
const zones = layer("zone", "Bus", shape("a", [square(0, 0, 2)], 10), shape("b", [square(2, 0, 2)], 30));
const countries = layer("country", "country", shape("DE", [square(0, 0, 4)], 40));

test("a point is in the smallest area around it", () => {
  const { areas } = paint([zones, countries], [zones, countries], "layer");
  assert.equal(areaAt(areas, [1, 1])?.shape.label, "a");
  assert.equal(areaAt(areas, [1, 3])?.shape.label, "DE");
  assert.equal(areaAt(areas, [5, 1]), undefined);
});

test("a hole is not in the area, and an island is", () => {
  const ring = shape("ring", [[square(0, 0, 9), square(3, 3, 3)], [square(20, 0, 1)]], null, "MultiPolygon");
  const rings = [layer("x", "Bus", ring)];
  const { areas } = paint(rings, rings, "layer");
  assert.equal(areaAt(areas, [4, 4]), undefined);
  assert.ok(areaAt(areas, [1, 4]));
  assert.ok(areaAt(areas, [20.5, 0.5]));
});

test("what stands for nothing cannot be clicked", () => {
  const sea = { ...shape("sea", [square(0, 0, 2)]), components: [] };
  const seas = [layer("sea", null, sea)];
  assert.equal(areaAt(paint(seas, seas, "layer").areas, [1, 1]), undefined);
});

test("only the finest layers have the colours of a metric", () => {
  const { areas, scale } = paint([zones, countries], [zones, countries], "demand");
  assert.deepEqual(scale, { low: 10, high: 30, isBalance: false });
  const filled = areas.filter(({ fill }) => fill).map(({ shape }) => shape.label);
  assert.deepEqual(filled.sort(), ["a", "b"]);
  // Without the zones, it is the turn of the countries.
  assert.equal(paint([zones, countries], [countries], "demand").scale?.high, 40);
});

test("infinite and missing values have no colour", () => {
  const some = layer("zone", "Bus", shape("a", [square(0, 0, 1)], "inf"), shape("b", [square(1, 0, 1)]), shape("c", [square(2, 0, 1)], 5));
  const { areas, scale } = paint([some], [some], "expansion_limit");
  assert.deepEqual(areas.map(({ fill }) => fill !== null), [false, false, true]);
  assert.deepEqual([scale?.low, scale?.high], [5, 5]);
});

test("nearly equal values have the same colour", () => {
  const even = layer("zone", "Bus", shape("a", [square(0, 0, 1)], 45), shape("b", [square(1, 0, 1)], 45.0000001));
  const [a, b] = paint([even], [even], "price").areas;
  assert.deepEqual(a!.fill, b!.fill);
});

test("a balance has zero in the middle", () => {
  const both = layer("zone", "Bus", shape("a", [square(0, 0, 1)], -10), shape("b", [square(1, 0, 1)], 5), shape("c", [square(2, 0, 1)], 0));
  const { areas, scale } = paint([both], [both], "net_balance");
  assert.equal(scale?.isBalance, true);
  assert.equal(new Set(areas.map(({ fill }) => String(fill))).size, 3);
});

test("the price of an area is the mean of its buses that have one", () => {
  const region: Shape = { ...shape("DE", []), components: ["a", "b", "c"].map((name) => ({ type: "Bus", name })) };
  assert.equal(priceOf(region, new Map([["a", 10], ["b", 20], ["c", null]])), 15);
  assert.equal(priceOf(region, new Map()), null);
});
