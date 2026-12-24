import assert from "node:assert/strict";
import { test } from "node:test";
import { readable, shortTime, ticks } from "../src/ui/scale.ts";

test("ticks are round and enclose the range", () => {
  assert.deepEqual(ticks(-480, 9270), [-5000, 0, 5000, 10000]);
  assert.deepEqual(ticks(0, 0.9), [0, 0.5, 1]);
});

test("large energies get a larger unit", () => {
  assert.deepEqual(readable([5000, null], "MWh"), { factor: 1, unit: "MWh" });
  assert.deepEqual(readable([-64000, 3], "MWh"), { factor: 1000, unit: "GWh" });
  assert.deepEqual(readable([2e7], "MW"), { factor: 1e6, unit: "TW" });
});

test("a snapshot without a date keeps its name", () => {
  assert.equal(shortTime("2030-06-01T14:00:00"), "06-01 14:00");
  assert.equal(shortTime("17"), "17");
});
