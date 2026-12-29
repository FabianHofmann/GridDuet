import assert from "node:assert/strict";
import { test } from "node:test";
import type { Attribute, Item, SweepInfo } from "../src/core/generated";
import { formOf, nameOf, spread, startOf, subjectsOf, valueNow, withChange } from "../src/features/optimization/sweep";

const item = (type: string, name: string, values: Item["values"]) => ({ type, name, values }) as Item;
const items = [
  item("Generator", "wind 1", { carrier: "wind", capital_cost: 700 }),
  item("Generator", "wind 2", { carrier: "wind", capital_cost: 700 }),
  item("Link", "electrolysis", { carrier: "hydrogen", capital_cost: 5 }),
  item("Store", "tank", { carrier: "hydrogen" }),
  item("Load", "city", { carrier: "AC", p_set: 5 }),
  item("GlobalConstraint", "CO2 limit", { constant: 60000 }),
];
const cost = { name: "capital_cost", kind: "number", default: 0 } as unknown as Attribute;

test("limits come first, and a carrier of several types has one entry for each", () => {
  assert.deepEqual(
    subjectsOf(items, [], null).map(({ label }) => label),
    ["Limit: CO2 limit", "Technology: hydrogen (links)", "Technology: hydrogen (stores)", "Technology: wind", "All loads"],
  );
  const selected = subjectsOf(items, [{ type: "Generator", name: "wind 1" }], null).at(-1)!;
  assert.deepEqual([selected.label, selected.names], ["Selected: wind 1", ["wind 1"]]);
});

test("values have the same distance and no rounding errors", () => {
  assert.deepEqual(spread(60000, 0, 7), [60000, 50000, 40000, 30000, 20000, 10000, 0]);
  assert.deepEqual(spread(0.7, 1.3, 7), [0.7, 0.8, 0.9, 1, 1.1, 1.2, 1.3]);
  assert.deepEqual(spread(1, 1, 5), []);
  assert.deepEqual(spread(1, NaN, 5), []);
  assert.equal(spread(0, 1, 1000).length, 25);
});

test("the present value is known if all have the same", () => {
  const [limit, , , wind] = subjectsOf(items, [], null);
  assert.equal(valueNow(wind!, cost, items), 700);
  const other = items.map((one) => (one.name === "wind 2" ? { ...one, values: {} } : one));
  assert.equal(valueNow(wind!, cost, other), null);
  const series = items.map((one) => (one.name === "wind 2" ? { ...one, series_attributes: ["capital_cost"] } : one));
  assert.equal(valueNow(wind!, cost, series), null);
  const start = startOf(limit!, "constant", 60000);
  assert.deepEqual([start.change, start.values[0], start.values.at(-1)], ["set", 60000, 0]);
  assert.ok(withChange(startOf(wind!, "capital_cost", 700), "set", 700).values.includes(700));
});

test("the page takes over what the agent has run", () => {
  const sensitivity = {
    type: "Generator",
    attribute: "capital_cost",
    change: "multiply",
    names: ["wind 2", "wind 1"],
    runs: [{ value: 1.2 }, { value: 1 }],
  } as unknown as SweepInfo;
  const subjects = subjectsOf(items, [], sensitivity);
  const form = formOf(sensitivity, subjects, items)!;
  assert.deepEqual([form.subject, form.values], [subjects[3]!.key, [1.2, 1]]);
  // Something that is in no list has an entry of its own.
  const one = { ...sensitivity, names: ["wind 2"] };
  assert.equal(subjectsOf(items, [], one).at(-1)!.label, "Last time: wind 2");
});

test("a value is called as the server calls its run", () => {
  assert.equal(nameOf("set", 60000), "60,000");
  assert.equal(nameOf("multiply", 0.9), "× 0.9");
  assert.equal(nameOf("add", 100), "+100");
  assert.equal(nameOf("add", -100), "-100");
});
