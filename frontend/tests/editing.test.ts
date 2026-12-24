import assert from "node:assert/strict";
import { test } from "node:test";
import { compare, parseBlock, parseCell, toValue, valueOf } from "../src/features/editing/cells.ts";
import { parseSeries, repeat, seriesText } from "../src/features/editing/series.ts";
import type { Attribute, Item } from "../src/core/generated.ts";
import { DEFAULTS, toArguments } from "../src/features/optimization/settings.ts";

test("a block from a spreadsheet keeps its empty cells", () => {
  assert.deepEqual(parseBlock("1\t\t3\r\n4\t5\t6\r\n"), [
    ["1", "", "3"],
    ["4", "5", "6"],
  ]);
});

test("cells hold numbers, texts or nothing", () => {
  assert.equal(parseCell(" 1e3 "), 1000);
  assert.equal(parseCell("inf"), "inf");
  assert.equal(parseCell(" "), null);
});

test("an empty number means the default, but an unset one is shown as empty", () => {
  const p_nom = { name: "p_nom", kind: "number", default: 0 } as Attribute;
  assert.equal(toValue(" ", p_nom), 0);
  assert.equal(toValue("7", p_nom), 7);
  const item: Item = { type: "Generator", name: "a", values: { p_nom: null } };
  assert.equal(valueOf(item, p_nom), null);
  assert.equal(valueOf({ ...item, values: {} }, p_nom), 0);
});

test("sorting knows infinity, numbers in names and empty cells", () => {
  assert.deepEqual([3, "inf", null, "-inf", 20].toSorted(compare), ["-inf", 3, 20, "inf", null]);
  assert.deepEqual(["b10", "b9", ""].toSorted(compare), ["b9", "b10", ""]);
});

test("a series can be pasted, repeated and scaled", () => {
  assert.deepEqual(parseSeries("1 2.5, 3;4\n"), { values: [1, 2.5, 3, 4], wrong: null });
  assert.equal(parseSeries("1 x 3").wrong, "x");
  assert.equal(parseSeries("1,5\n2,5").wrong, "1,5");
  assert.deepEqual(parseSeries("1,2,3\n").values, [1, 2, 3]);
  assert.deepEqual(repeat([1, 2], 5), [1, 2, 1, 2, 1]);
  assert.equal(seriesText([0.1 * 3, 1100]), "0.3\n1100");
});

test("solver settings become options of the solver", () => {
  assert.deepEqual(toArguments(DEFAULTS), {
    solver: "highs",
    options: {},
    linearized_unit_commitment: false,
  });
  const chosen = { method: "ipm", timeLimit: "60", gap: "1", others: "presolve = off\nbad\nx=2" };
  assert.deepEqual(toArguments({ ...DEFAULTS, ...chosen }).options, {
    solver: "ipm",
    time_limit: 60,
    mip_rel_gap: 0.01,
    presolve: "off",
    bad: "",
    x: 2,
  });
  // The names of these options belong to HiGHS.
  assert.deepEqual(toArguments({ ...DEFAULTS, ...chosen, solver: "gurobi" }).options, {
    presolve: "off",
    bad: "",
    x: 2,
  });
});
