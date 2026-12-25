import assert from "node:assert/strict";
import test from "node:test";
import type { Item } from "../src/core/generated.ts";
import { fading } from "../src/features/map/fading.ts";

const item = (type: string, name: string) => ({ type, name, values: {} }) as unknown as Item;
const bus = (name: string) => ({ items: [item("Bus", name)] });
const [north, south] = [bus("north"), bus("south")];
const [gas, line] = [item("Generator", "gas"), item("Line", "line")];
const drawing = {
  buses: [north, south],
  badges: [{ bus: north, items: [gas] }],
  branches: [{ items: [line] }],
};
const select = (names: string[], proposed: string[] = [], shown = true) =>
  fading(
    drawing,
    ({ name }) => names.includes(name),
    ({ name }) => proposed.includes(name),
    () => shown,
  );

test("nothing fades without a selection on the map", () => {
  for (const names of [[], ["some carrier"]]) {
    const { isFading, isFaded, isDotFaded } = select(names);
    assert.equal(isFading || isFaded([line]) || isDotFaded(north), false);
  }
});

test("what is not selected fades, but no proposal", () => {
  const { isFaded, isDotFaded } = select(["south"], ["line"]);
  assert.deepEqual([isDotFaded(south), isDotFaded(north)], [false, true]);
  assert.deepEqual([isFaded([line]), isFaded([gas])], [false, true]);
});

test("a selected asset can be found, also without room for its badge", () => {
  const { isNameFaded, isDotFaded } = select(["gas"]);
  assert.deepEqual([isNameFaded(north), isDotFaded(north)], [false, true]);
  assert.equal(isNameFaded(south), true);
  const crowded = select(["gas"], [], false);
  assert.deepEqual([crowded.isDotFaded(north), crowded.isDotFaded(south)], [false, true]);
});
