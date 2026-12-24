import assert from "node:assert/strict";
import { test } from "node:test";
import { discountRate } from "../src/features/parts/discount.ts";
import { shortTime } from "../src/ui/scale.ts";

test("the discount rate comes back from the weights of the periods", () => {
  const periods = (rate: number, years: number[], length: number) =>
    years.map((year) => {
      let weight = 0;
      for (let t = year; t < year + length; t++) weight += (1 + rate) ** -(t - years[0]!);
      return { year, years: length, weight };
    });
  assert.equal(discountRate(periods(0.05, [2030, 2040], 10)), 5);
  assert.equal(discountRate(periods(0.05, [2030, 2031, 2032], 1)), 5);
  assert.equal(discountRate(periods(0, [2030], 1)), 0);
  assert.equal(discountRate([]), 0);
  assert.equal(discountRate(periods(0.05, [2030, 2040], 5)), null);
  assert.equal(discountRate([{ year: 2030, years: 10, weight: 30 }]), null);
});

test("a time keeps its investment period", () => {
  assert.equal(shortTime("2040 2030-06-01T13:00:00"), "2040 06-01 13:00");
  assert.equal(shortTime("2030-06-01T13:00:00"), "06-01 13:00");
  assert.equal(shortTime("2040 3"), "2040 3");
});
