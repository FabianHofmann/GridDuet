import assert from "node:assert/strict";
import { test } from "node:test";
import type { Block } from "../src/core/generated.ts";
import { changesFrom, movedTo, sectionAt } from "../src/features/results/report/sections.ts";

const blocks = [["a", "text"], ["one", "section"], ["b", "chart"], ["two", "section"], ["c", "chart"]].map(
  ([id, kind]) => ({ id, kind }) as Block,
);

test("a block goes to the end of a section", () => {
  assert.equal(sectionAt(blocks, 0), null);
  assert.equal(sectionAt(blocks, 4), "two");
  assert.deepEqual(movedTo(blocks, "c", "one"), ["a", "one", "b", "c", "two"]);
  assert.deepEqual(movedTo(blocks, "b", "two"), ["a", "one", "two", "c", "b"]);
  assert.deepEqual(movedTo(blocks, "c", null), ["a", "c", "one", "b", "two"]);
});

test("a figure takes only what was changed since it was opened", () => {
  const wind = [{ type: "Generator" as const, name: "wind" }];
  const before = { metric: "supply" as const, chart: "bars" as const, group_by: "carrier", where: {}, components: wind };
  assert.deepEqual(changesFrom(before, { ...before }, { bus_carrier: ["AC"] }), {});
  // The energy carrier of the figure stays with another filter, and goes with another selection.
  const filter = { type: ["Generator"] };
  assert.deepEqual(changesFrom(before, { ...before, where: filter }, { bus_carrier: ["AC"] }), { where: { ...filter, bus_carrier: ["AC"] } });
  assert.deepEqual(changesFrom(before, { ...before, components: null }, { bus_carrier: ["AC"] }), { components: null, where: {} });
  // Another chart may group in its own way, so it takes the groups that are shown.
  const { group_by, split_by, chart } = changesFrom(before, { ...before, chart: "time" }, null);
  assert.deepEqual([group_by, split_by, chart], ["carrier", undefined, "time"]);
});
