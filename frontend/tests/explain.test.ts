import assert from "node:assert/strict";
import { test } from "node:test";
import { named } from "../src/features/results/explain/named.ts";

const bus = (name: string) => ({ type: "Bus" as const, name });

test("the names of components in a sentence become links", () => {
  const found = named("Hamburg wind is behind Hamburg.", [bus("Hamburg"), bus("Hamburg wind")]);
  assert.deepEqual(found, [bus("Hamburg wind"), " is behind ", bus("Hamburg"), "."]);
});

test("a name is not found within a number or a word", () => {
  assert.deepEqual(named("1,200 of 11 MW at 1.", [bus("1")]), ["1,200 of 11 MW at ", bus("1"), "."]);
});
