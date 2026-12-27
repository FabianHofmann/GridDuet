import assert from "node:assert/strict";
import { test } from "node:test";
import { isSame, reuse } from "../src/core/reuse.ts";

const item = (name: string, cost = 1) => ({ name, values: { cost, buses: ["a", "b"] } });
const keyOf = ({ name }: { name: string }) => name;

test("an edit gives a new object only for what has changed", () => {
  const before = [item("wind"), item("gas")];
  const now = reuse(before, [item("wind"), item("gas", 2)], keyOf);
  assert.notEqual(now, before);
  assert.equal(now[0], before[0]);
  assert.deepEqual(now[1], item("gas", 2));
});

test("the list itself stays if nothing has changed", () => {
  const before = [item("wind"), item("gas")];
  assert.equal(reuse(before, [item("wind"), item("gas")], keyOf), before);
});

test("another order, a new and a missing one give a new list", () => {
  const before = [item("wind"), item("gas")];
  for (const names of [["gas", "wind"], ["wind", "gas", "coal"], ["wind"], []]) {
    const now = reuse(before, names.map((name) => item(name)), keyOf);
    assert.notEqual(now, before);
    assert.deepEqual(now.map(keyOf), names);
  }
});

test("values are compared to the last level", () => {
  assert.ok(isSame({ a: [1, { b: null }] }, { a: [1, { b: null }] }));
  assert.ok(isSame(NaN, NaN));
  for (const [a, b] of [
    [{ a: undefined }, {}],
    [{ a: undefined }, { b: undefined }],
    [[1], { 0: 1 }],
    [null, {}],
    [[1, 2], [1]],
    // What is in these is not looked at, so they count as new.
    [new Map([[1, 1]]), new Map([[1, 2]])],
    [new Set([1]), new Set([1])],
  ])
    assert.ok(!isSame(a, b));
});

test("without a proposal, an edit changes nothing for the other elements", async () => {
  Object.assign(globalThis, { location: { hash: "" }, sessionStorage: { getItem: () => null } });
  const { withProposal } = await import("../src/core/preview.ts");
  assert.equal(withProposal([], null).kinds, withProposal([], null).kinds);
});
