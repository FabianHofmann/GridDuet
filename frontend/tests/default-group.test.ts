import assert from "node:assert/strict";
import test from "node:test";
import type { AnalysisChoices, Shown } from "../src/core/generated.ts";

// The API client reads the token from the address of the page.
Object.assign(globalThis, {
  location: { hash: "", pathname: "/", search: "" },
  sessionStorage: { getItem: () => null, setItem: () => {} },
  history: { replaceState: () => {} },
});
const { resolve, setupOf } = await import("../src/features/results/analysis/state.ts");

const choicesWith = (...keys: string[]) =>
  ({
    metrics: [
      { key: "energy_balance", group_by: "bus_carrier", split_by: "carrier", by_composite: true, is_sum: true, over_time: true },
      { key: "capacity", group_by: "carrier", split_by: null, by_composite: false, is_sum: true, over_time: false },
    ],
    groupings: keys.map((key) => ({ key, label: key, is_place: false, is_case: false, values: [] })),
  }) as unknown as AnalysisChoices;
const known = choicesWith("carrier", "bus_carrier", "type", "composite");
const both: Shown[] = [{ type: "Composite", name: "a" }, { type: "Composite", name: "b" }];
const shown = (request: object, only: Shown[] | null, choices = known) => {
  const { groupBy, splitBy } = resolve(setupOf(1, { metric: "energy_balance", ...request }, only), choices, only);
  return [groupBy, splitBy];
};

test("several composites are compared by default", () => {
  assert.deepEqual(shown({}, both), ["composite", null]);
  assert.deepEqual(shown({}, both.slice(1)), ["bus_carrier", "carrier"]);
  assert.deepEqual(shown({}, [...both, { type: "Load", name: "l" }]), ["bus_carrier", "carrier"]);
  assert.deepEqual(shown({}, null), ["bus_carrier", "carrier"]);
  assert.deepEqual(shown({ metric: "capacity" }, both), ["carrier", null]);
  assert.deepEqual(shown({ group_by: "type" }, both), ["type", null]);
});

test("results without composites, or split by them, are not grouped by them", () => {
  assert.deepEqual(shown({}, both, choicesWith("carrier", "bus_carrier")), ["bus_carrier", "carrier"]);
  assert.deepEqual(shown({ split_by: "composite" }, both), ["carrier", "composite"]);
});
