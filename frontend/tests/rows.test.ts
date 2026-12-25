import assert from "node:assert/strict";
import { test } from "node:test";
import { changesTo, type Row } from "../src/features/explorer/rows.ts";

const north: Row = { old: "north", name: "north", values: { goal: "5" } };
const south: Row = { old: "south", name: "south", values: {} };

test("a new group without labels takes those of the components", () => {
  const rows = [{ old: null, name: "", values: {} }];
  assert.deepEqual(changesTo("country", [], rows), { name: "country" });
});

test("only what differs is sent", () => {
  assert.deepEqual(changesTo("region", [north, south], [north, south]), { name: "region", labels: {} });
  const rows = [
    { ...north, name: "coast", values: { goal: "" } },
    { old: null, name: " east ", values: { color: "red" } },
    { old: null, name: "", values: {} },
  ];
  assert.deepEqual(changesTo("region", [north, south], rows), {
    name: "region",
    labels: { coast: { goal: "" }, east: { color: "red" } },
    rename: { north: "coast" },
    remove: ["south"],
  });
});
