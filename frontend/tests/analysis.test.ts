import assert from "node:assert/strict";
import { test } from "node:test";
import { scaleOf, show, slices, toCsv } from "../src/features/results/analysis/numbers.ts";

test("a pie without negative values goes all the way round", () => {
  const { size, slices: found } = slices([1, 0, 3]);
  assert.equal(size, 4);
  assert.deepEqual(found.map(({ part }) => part), [0, 2]);
  assert.equal(found.at(-1)!.to, 2 * Math.PI);
});

test("supply is above and demand below, on the same scale", () => {
  const { size, slices: found } = slices([4, -2]);
  assert.equal(size, 4);
  const [supply, demand] = found.map(({ from, to }) => to - from);
  assert.equal(supply, Math.PI);
  assert.equal(demand, Math.PI / 2);
  assert.equal(found[0]!.from, -Math.PI / 2);
  assert.equal(found[1]!.from, Math.PI / 2);
});

test("large amounts get a readable unit", () => {
  assert.deepEqual(scaleOf([25_000, null], "MWh"), { factor: 1000, unit: "GWh" });
  assert.deepEqual(scaleOf([-3e7], ""), { factor: 1e6, unit: "million" });
  assert.deepEqual(scaleOf([50], "%"), { factor: 1, unit: "%" });
  assert.equal(show(-0.001), "0");
});

test("names cannot break a table or run as a formula", () => {
  assert.equal(toCsv([["a,b", 'c"d', -1, null], ["=1+1", "x", 2, ""]]), '"a,b","c""d",-1,\r\n\'=1+1,x,2,\r\n');
});
