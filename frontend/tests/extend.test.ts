import assert from "node:assert/strict";
import { test } from "node:test";
import type { Item } from "../src/core/generated.ts";
import { extensions } from "../src/features/editing/extend.ts";

const item = (type: Item["type"], name: string, values: Item["values"] = {}): Item => ({
  type,
  name,
  values,
});
const ALL = [
  item("Bus", "a"),
  item("Bus", "b"),
  item("Generator", "wind a", { bus: "a", carrier: "wind" }),
  item("Generator", "wind b", { bus: "b", carrier: "wind" }),
  item("Generator", "gas b", { bus: "b", carrier: "gas" }),
  item("Line", "a-b", { bus0: "a", bus1: "b" }),
];
const sizes = (name: string) =>
  Object.fromEntries(
    extensions(ALL, ALL.filter((i) => i.name === name)).map(({ label, items }) => [label, items.length]),
  );

test("a selection grows by carrier, bus and type", () => {
  assert.deepEqual(sizes("wind a"), {
    "Same carrier": 2,
    "All at this bus": 3,
    "All generators": 3,
  });
  assert.deepEqual(sizes("a"), { "All at this bus": 3, "All buses": 2 });
});

test("nothing is offered that would change nothing", () => {
  assert.deepEqual(extensions(ALL, ALL), []);
  assert.deepEqual(extensions(ALL, []), []);
});

test("groups of the same size are not the same group", () => {
  const all = [
    item("Bus", "a"),
    item("Generator", "gas a", { bus: "a", carrier: "gas" }),
    item("Load", "town", { bus: "a" }),
    item("Generator", "gas b", { bus: "b", carrier: "gas" }),
    item("Generator", "gas c", { bus: "c", carrier: "gas" }),
  ];
  const labels = extensions(all, [all[1]!]).map(({ label }) => label);
  assert.deepEqual(labels, ["Same carrier", "All at this bus"]);
});
