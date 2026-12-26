import assert from "node:assert/strict";
import { test } from "node:test";
import { pickCase } from "../src/core/cases";
import type { AnalysisChoices, ShownCases } from "../src/core/generated";
import { byCase, casesOf, references } from "../src/features/results/analysis/compared";

type Metric = AnalysisChoices["metrics"][number];
const supply = { label: "Supply", adds_up_over_periods: true, same_in_scenarios: false } as Metric;
const capacity = { label: "Capacity", adds_up_over_periods: false, same_in_scenarios: true } as Metric;
const both: ShownCases = { scenarios: ["calm", "windy"], expected: true, periods: [2030, 2040], total: true, difference: null };

test("a click shows one case, and with Ctrl it joins the others", () => {
  assert.deepEqual(pickCase(["calm", "windy"], "calm", false), ["calm"]);
  assert.deepEqual(pickCase(["calm"], "windy", true), ["calm", "windy"]);
  assert.deepEqual(pickCase(["calm", "windy"], "calm", true), ["windy"]);
});

test("bars show all chosen cases", () => {
  assert.deepEqual(casesOf(both, "bars", supply, "carrier"), { cases: both, note: null, problem: null });
});

test("the sum of all periods has no place over time", () => {
  assert.equal(casesOf(both, "time", supply, "carrier").cases.total, false);
  const alone = { ...both, periods: [] };
  assert.match(casesOf(alone, "time", supply, "carrier").problem!, /Choose a period/);
  assert.match(casesOf(alone, "bars", capacity, "carrier").problem!, /does not add up/);
});

test("a capacity is shown once for all scenarios, unless they are the groups", () => {
  const { cases, note } = casesOf({ ...both, difference: "scenario" }, "bars", capacity, "carrier");
  assert.deepEqual(cases, { scenarios: ["calm"], expected: false, periods: [2030, 2040], total: false, difference: null });
  assert.match(note!, /same in all scenarios/);
  assert.deepEqual(casesOf(both, "bars", capacity, "scenario").cases.scenarios, ["calm", "windy"]);
});

test("a map has room for one case and says which", () => {
  const { cases, note } = casesOf(both, "map", supply, "bus");
  assert.deepEqual(cases, { scenarios: ["calm"], expected: false, periods: [2030], total: false, difference: null });
  assert.match(note!, /calm, 2030/);
});

test("a difference needs something to subtract", () => {
  assert.deepEqual(references(both).map(({ name }) => name), ["calm", "2030"]);
  assert.deepEqual(references({ ...both, scenarios: ["calm"], expected: false, periods: [2030], total: false }), []);
});

test("the parts of a chart belong to their cases", () => {
  const parts = [{ case: "calm", key: 1 }, { case: "windy", key: 1 }, { case: "calm", key: 2 }];
  assert.deepEqual(byCase(parts).map(([name, { length }]) => [name, length]), [["calm", 2], ["windy", 1]]);
});
