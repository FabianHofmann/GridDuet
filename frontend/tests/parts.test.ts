import assert from "node:assert/strict";
import { test } from "node:test";
import { discountRate } from "../src/features/parts/discount.ts";
import { shortTime } from "../src/ui/scale.ts";

test("the discount rate comes back from the weight of a period", () => {
  let weight = 0;
  for (let year = 0; year < 10; year++) weight += 1.05 ** -year;
  assert.equal(discountRate(10, weight), 5);
  assert.equal(discountRate(10, 10), 0);
  assert.equal(discountRate(1, 1), 0);
});

test("a time keeps its investment period", () => {
  assert.equal(shortTime("2040 2030-06-01T13:00:00"), "2040 06-01 13:00");
  assert.equal(shortTime("2030-06-01T13:00:00"), "06-01 13:00");
  assert.equal(shortTime("2040 3"), "2040 3");
});
