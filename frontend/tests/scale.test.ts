import assert from "node:assert/strict";
import { test } from "node:test";
import { amountOf, rateOf } from "../src/core/units.ts";
import { dayOrNight, hasYears, readable, shortEnds, shortTime, ticks } from "../src/ui/scale.ts";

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

test("a time over several years has them in its dates", () => {
  assert.equal(shortTime("1950-01-01T00:00:00", true), "1950-01-01 00:00");
  assert.ok(hasYears("1950-01-01T00:00:00", "2020-10-11T01:00:00"));
  assert.ok(!hasYears("2030-01-01T00:00:00", "2030-12-31T23:00:00"));
  // The investment period comes first anyway.
  assert.ok(!hasYears("2030 2030-01-01T00:00:00", "2040 2040-12-31T23:00:00"));
  assert.ok(!hasYears("0", "17"));
  assert.ok(!hasYears());
  assert.deepEqual(shortEnds("1950-01-01 00:00", "2020-10-11 01:00", 150), ["1950-01-01", "2020-10-11"]);
});

test("a snapshot is by day or by night if the steps are short enough to tell", () => {
  const day = { count: 24, first: "2030-06-01T00:00:00", last: "2030-06-01T23:00:00" };
  assert.equal(dayOrNight("2030-06-01T14:00:00", day), "day");
  assert.equal(dayOrNight("2030-06-01T05:00:00", day), "night");
  assert.equal(dayOrNight("2030-06-01T20:00:00", day), "night");
  const periods = { count: 48, first: "2030 2013-06-01T00:00:00", last: "2040 2013-06-01T23:00:00" };
  assert.equal(dayOrNight("2030 2013-06-01T14:00:00", periods), "day");
  const daily = { count: 365, first: "2030-01-01T00:00:00", last: "2030-12-31T00:00:00" };
  assert.equal(dayOrNight("2030-06-01T00:00:00", daily), null);
  const halfDays = { count: 361, first: "2030-01-01T00:00:00", last: "2030-06-30T00:00:00" };
  assert.equal(dayOrNight("2030-06-01T12:00:00", halfDays), null);
  assert.equal(dayOrNight("17", { count: 24, first: "0", last: "23" }), null);
});

test("tonnes have larger units, too", () => {
  assert.deepEqual(readable([18.6e6], "t"), { factor: 1e6, unit: "Mt" });
  assert.deepEqual(readable([43_400], "t/h"), { factor: 1e3, unit: "kt/h" });
  assert.deepEqual(readable([5e9], "per t"), { factor: 1, unit: "per t" });
});

test("a bus says what it counts", () => {
  assert.deepEqual(["", "MWh_LHV", "MW", "t_co2", "t/h"].map(amountOf), ["MWh", "MWh", "MWh", "t", "t"]);
  assert.deepEqual(["MWhel", "mwh", "GWth", "MWh/a", "-", "t/a", "kg"].map(amountOf), ["MWh", "MWh", "GWh", "MWh", "MWh", "t", "kg"]);
  assert.deepEqual(["MWh", "t"].map(rateOf), ["MW", "t/h"]);
});

test("the ends of an axis do not overlap", () => {
  assert.deepEqual(shortEnds("06-01 00:00", "06-01 23:00", 600), ["06-01 00:00", "06-01 23:00"]);
  assert.deepEqual(shortEnds("06-01 00:00", "06-01 23:00", 125), ["06-01 00:00", "23:00"]);
  assert.deepEqual(shortEnds("06-01 00:00", "06-01 23:00", 80), ["00:00", "23:00"]);
  assert.deepEqual(shortEnds("01-01 00:00", "12-31 23:00", 125), ["01-01", "12-31"]);
});
