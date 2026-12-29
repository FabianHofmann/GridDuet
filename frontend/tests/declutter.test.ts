import assert from "node:assert/strict";
import { test } from "node:test";
import {
  clickRadius,
  covered,
  declutter,
  dotRadius,
  outline,
  project,
  usualDistance,
  worldSize,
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

test("a selected bus grows, and others at the same place stay visible around it", () => {
  const outside = ({ radius, width }: { radius: number; width: number }) => radius + width / 2;
  for (const radius of [2.5, 5, 8]) {
    const plain = outline(radius, 0, false, 0);
    const selected = outline(radius, 0, true, 0);
    assert.ok(outside(selected) > outside(plain) + 3);
    assert.ok(selected.halo > outside(selected));
    assert.ok(outside(outline(radius, 1, false, 1)) > outside(selected) + 2);
    assert.ok(outside(outline(radius, 1, true, 1)) > outside(selected) + 2);
    // All of many buses at one place are selected.
    for (let rank = 1; rank < 24; rank++)
      assert.ok(
        outside(outline(radius, rank, true, rank)) > outside(outline(radius, rank - 1, true, rank - 1)),
      );
    assert.ok(outline(radius, 23, true, 23).radius < outline(radius, 23, false, 0).radius + 20);
  }
});

test("a small dot has a larger area to click, up to half way to the next bus", () => {
  assert.equal(clickRadius(2.5, 100 / worldSize(3), 3), 14);
  assert.equal(clickRadius(2.5, 12 / worldSize(3), 3), 6);
  assert.equal(clickRadius(2.5, 1 / worldSize(3), 3), 2.5);
});

test("names of the background stay clear of the label, the bus and the badges", () => {
  const alone = bus("a", 10, 50);
  const radius = 8;
  const [label, badges] = covered(alone, declutter([alone], 5, radius), radius);
  const [top, bottom] = [-1, 1].map((side) => label!.offset[1] + (side * label!.size[1]) / 2);
  assert.ok(top! <= -radius - 20 && bottom! >= radius);
  assert.equal(label!.size[0], alone.labelWidth);
  assert.equal(badges!.offset[0] - badges!.size[0] / 2, radius + 5);

  // Below the bus, the name of a city above it would still say the same again.
  const below = covered(alone, { labels: new Map([["a", 22]]), badges: new Set(), hidden: new Map() }, radius);
  assert.equal(below.length, 1);
  assert.ok(below[0]!.offset[1] - below[0]!.size[1] / 2 <= -radius - 20);
  assert.deepEqual(covered(alone, { labels: new Map(), badges: new Set(), hidden: new Map() }, radius), []);
});

test("badges that do not fit leave a mark, or are at least counted", () => {
  // The second bus is just right of the first one, where the badges of that one are.
  const crowd = [bus("a", 10, 50), bus("b", 10.8, 50)];
  const { badges, hidden } = declutter(crowd, 5, 8);
  assert.deepEqual([...badges, ...hidden.keys()].sort(), ["a", "b"]);
  assert.ok(hidden.size > 0);
  for (const mark of hidden.values()) assert.ok(mark);
  const many = Array.from({ length: 400 }, (_, i) => bus(`${i}`, 6 + (i % 20) * 0.1, 47 + Math.floor(i / 20) * 0.1));
  const packed = declutter(many, 5, 3);
  assert.equal(packed.badges.size + packed.hidden.size, 400);
  assert.ok([...packed.hidden.values()].every((mark) => mark === null));
});
