import assert from "node:assert/strict";
import { test } from "node:test";
import {
  declutter,
  dotRadius,
  project,
  usualDistance,
  type Place,
} from "../src/features/map/declutter.ts";

const bus = (name: string, x: number, y: number, rank = 0): Place => ({
  name,
  ...project(x, y),
  rank,
  labelWidth: 60,
  badgesWidth: 40,
});

test("a bus that stands alone shows everything", () => {
  const { labels, badges } = declutter([bus("a", 10, 50)], 5, 8);
  assert.ok(labels.get("a")! < 0, "the label is above the bus");
  assert.ok(badges.has("a"));
});

test("zooming in shows more labels", () => {
  const buses = Array.from({ length: 400 }, (_, i) =>
    bus(`${i}`, 6 + (i % 20) * 0.4, 47 + Math.floor(i / 20) * 0.4),
  );
  const distance = usualDistance(buses);
  const shown = [4, 6, 8, 11].map(
    (zoom) => declutter(buses, zoom, dotRadius(distance, zoom)).labels.size,
  );
  assert.deepEqual(shown, [...shown].sort((a, b) => a - b));
  assert.ok(shown[0]! < 40, `${shown[0]} labels when zoomed out`);
  assert.equal(shown.at(-1), 400);
});

test("the first bus wins, and the next one puts its label below", () => {
  const { labels } = declutter([bus("a", 10, 50), bus("b", 10.01, 50)], 5, 8);
  assert.ok(labels.get("a")! < 0);
  assert.ok(labels.get("b")! > 0);
});

test("buses at the same place all show a label", () => {
  const { labels } = declutter([0, 1, 2].map((rank) => bus(`${rank}`, 10, 50, rank)), 5, 8);
  assert.equal(new Set(labels.values()).size, 3);
});

test("no buses, one bus and equal places have a distance", () => {
  for (const buses of [[], [bus("a", 1, 1)], [bus("a", 1, 1), bus("b", 1, 1)]])
    assert.equal(dotRadius(usualDistance(buses), 5), 8);
});
