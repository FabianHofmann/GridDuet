import assert from "node:assert/strict";
import { test } from "node:test";
import { extent, halfSlices, number, scaleOf, show, slice, slices, toCsv } from "../src/features/results/analysis/numbers.ts";
import { usualGroups } from "../src/features/results/analysis/usual.ts";
import { entriesOf } from "../src/features/results/analysis/sides.ts";

test("a balance is grouped like on the server", () => {
  const metric = { group_by: "bus_carrier", split_by: "carrier" } as Parameters<typeof usualGroups>[0];
  const usual = (...args: [Parameters<typeof usualGroups>[1], string | null, string | null]) =>
    Object.values(usualGroups(metric, ...args, false));
  assert.deepEqual(usual("bars", null, null), ["bus_carrier", "carrier"]);
  assert.deepEqual(usual("time", null, null), ["carrier", null]);
  assert.deepEqual(usual("bars", null, "carrier"), ["bus_carrier", "carrier"]);
  assert.deepEqual(usual("bars", null, "country"), ["carrier", "country"]);
  assert.deepEqual(usual("bars", "bus_carrier", null), ["bus_carrier", null]);
  // A split of the bars stays chosen, but means nothing over time.
  assert.deepEqual(usual("time", null, "carrier")[0], "carrier");
  assert.deepEqual(Object.values(usualGroups(metric, "bars", null, null, true)), ["composite", null]);
});

test("a part on both sides of a balance has one line", () => {
  const part = (key: string, side: "supply" | "withdrawal" | null) => ({ key, label: key, color: "", side });
  const parts = [part("gas", "supply"), part("battery", "supply"), part("battery", "withdrawal")];
  const found = entriesOf(parts, (_, i) => String(i));
  assert.deepEqual(found.map(({ key, value, withdrawn }) => [key, value, withdrawn]), [
    ["gas", "0", ""],
    ["battery", "1", "2"],
  ]);
  assert.equal(entriesOf([part("gas", null)], () => "5")[0]!.withdrawn, undefined);
});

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
  assert.deepEqual(scaleOf([25_000, null], { unit: "MWh" }), { factor: 1000, unit: "GWh" });
  assert.deepEqual(scaleOf([-3e7], { unit: "" }), { factor: 1e6, unit: "million" });
  assert.deepEqual(scaleOf([50], { unit: "%" }), { factor: 1, unit: "%" });
  const currency = "EUR";
  assert.deepEqual(scaleOf([-3e7], { unit: "", currency }), { factor: 1e6, unit: "million EUR" });
  assert.deepEqual(scaleOf([5], { unit: "", currency }), { factor: 1, unit: "EUR" });
  assert.deepEqual(scaleOf([50], { unit: "per MWh", currency }), { factor: 1, unit: "EUR per MWh" });
  assert.deepEqual(scaleOf([50], { unit: "MWh", currency }), { factor: 1, unit: "MWh" });
  assert.equal(show(-0.001), "0");
});

test("names cannot break a table or run as a formula", () => {
  assert.equal(toCsv([["a,b", 'c"d', -1, null], ["=1+1", "x", 2, ""]]), '"a,b","c""d",-1,\r\n\'=1+1,x,2,\r\n');
});

test("a slice that is nearly the whole pie is still there", () => {
  for (const [radius, values] of [[2.5, [1000, 0.1]], [34, [1e6, 15]], [14, [1]]] as const) {
    const [{ from, to }] = slices([...values]).slices as [{ from: number; to: number }];
    const points = slice(radius, from, to).match(/-?[\d.]+ -?[\d.]+(?=A|Z)/g)!;
    points.slice(1).forEach((point, i) => assert.notEqual(point, points[i]));
  }
});

test("an infinite capacity has a name but no length", () => {
  assert.equal(show(number("inf")), "∞");
  assert.equal(extent("inf"), 0);
  assert.deepEqual(scaleOf([Infinity, 25_000], { unit: "MW" }), { factor: 1000, unit: "GW" });
  assert.equal(toCsv([[Infinity]]), "inf\r\n");
});

test("a statistic fills its half of a circle", () => {
  const above = halfSlices([3, 0, -1], false);
  assert.equal(above.size, 4);
  assert.deepEqual(above.slices.map(({ part }) => part), [0, 2]);
  assert.ok(Math.abs(above.slices[0]!.from + Math.PI / 2) < 1e-9);
  assert.ok(Math.abs(above.slices[1]!.to - Math.PI / 2) < 1e-9);
  const below = halfSlices([5], true).slices[0]!;
  assert.deepEqual([below.from, below.to].map((x) => x / Math.PI), [0.5, 1.5]);
  assert.deepEqual(halfSlices([0], true), { size: 0, slices: [] });
});
