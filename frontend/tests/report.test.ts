import assert from "node:assert/strict";
import { test } from "node:test";
import type { Block } from "../src/core/generated.ts";
import { together, type Box, type Reach } from "../src/features/results/analysis/beside.ts";
import { changesFrom, movedTo, rowsOfMaps, sectionAt } from "../src/features/results/report/sections.ts";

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
  assert.deepEqual(changesFrom(before, { ...before, per: null }), {});
  const filter = { "not type": ["Generator"] };
  assert.deepEqual(changesFrom(before, { ...before, where: filter, per: "total" }), { where: filter, per: "total" });
  assert.deepEqual(changesFrom(before, { ...before, components: null }), { components: null });
  // Another chart may group in its own way, so it takes the groups that are shown.
  const { group_by, split_by, chart } = changesFrom(before, { ...before, chart: "time" });
  assert.deepEqual([group_by, split_by, chart], ["carrier", undefined, "time"]);
});

test("maps beside each other share their scale and area", () => {
  const map = { kind: "chart", chart: "map", width: "half" } as const;
  const blocks = [{ ...map, id: "a" }, { ...map, id: "b" }, { ...map, id: "c", width: null }, { ...map, id: "d" }];
  assert.deepEqual(rowsOfMaps(blocks), [{ id: "a", row: "a" }, { id: "b", row: "a" }, null, { id: "d", row: "d" }]);

  const own: Reach = { circles: "cost", low: 1, high: 5, most: 5, secondMost: 2, count: 3, lines: "MW", widest: 10, box: [[0, 10], [40, 50]] };
  const larger: Reach = { ...own, low: 0, high: 4, most: 9, secondMost: 4, count: 5, widest: 30, box: [[-5, 8], [42, 55]] };
  assert.deepEqual(together(own, [larger]), { ...larger, high: 5, box: [[-5, 10], [40, 55]] });
  // Circles of something else keep their own scale, but the lines are the same.
  const other = together(own, [{ ...larger, circles: "price" }]);
  assert.deepEqual([other.most, other.secondMost, other.widest], [5, 2, 30]);
  // Also through one in between, and without a place of its own.
  const boxes = [[[0, 5], [0, 5]], [[4, 10], [0, 5]], [[9, 15], [0, 5]]] as Box[];
  for (const box of [...boxes, null])
    assert.deepEqual(together({ ...own, box }, boxes.map((box) => ({ ...own, box }))).box, [[0, 15], [0, 5]]);
  // A map elsewhere would only make both small.
  assert.deepEqual(together(own, [{ ...own, box: [[100, 110], [40, 50]] }]).box, own.box);
});
