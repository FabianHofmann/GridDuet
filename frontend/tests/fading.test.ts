import assert from "node:assert/strict";
import test from "node:test";
import type { Item } from "../src/core/generated.ts";
import { fading, layered } from "../src/features/map/fading.ts";

const item = (type: string, name: string) => ({ type, name, values: {} }) as unknown as Item;
const bus = (name: string) => ({ items: [item("Bus", name)] });
const [north, south] = [bus("north"), bus("south")];
const [gas, line] = [item("Generator", "gas"), item("Line", "line")];
const drawing = {
  buses: [north, south],
  badges: [{ bus: north, items: [gas] }],
  branches: [{ items: [line] }],
};
const select = (names: string[], proposed: string[] = [], shown = true) => {
  const found = fading(
    drawing,
    ({ name }) => names.includes(name),
    ({ name }) => proposed.includes(name),
  );
  return { ...found, isDotFaded: (one: typeof north) => found.isDotFaded(one, shown) };
};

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

test("faded branches between the same two places are drawn once, below the others", () => {
  const branch = (name: string, from: string, to: string) => ({ name, from, to });
  const all = [
    branch("chosen", "a", "b"),
    branch("faint 1", "a", "b"),
    branch("faint 2", "b", "a"),
    branch("elsewhere", "a", "c"),
    branch("also chosen", "b", "a"),
  ];
  const drawn = layered(
    all,
    ({ name }) => !name.includes("chosen"),
    ({ from, to }) => [from, to].sort().join(),
  );
  assert.deepEqual(
    drawn.map(({ name }) => name),
    ["faint 2", "elsewhere", "chosen", "also chosen"],
  );
});
