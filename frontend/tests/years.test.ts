import assert from "node:assert/strict";
import { test } from "node:test";
import type { Analysis, OpenNetwork } from "../src/core/generated";
import { haveYears, panelsOf } from "../src/features/results/analysis/years";

const years = [
  { case: "late_2040", year: 2040, pathway: "late", network: 4, is_period: false },
  { case: "early_2030", year: 2030, pathway: "early", network: 1, is_period: false },
  { case: "early_2040", year: 2040, pathway: "early", network: 2, is_period: false },
];
const group = (key: string, where: string, total: number | null) => ({ key, label: key, color: "", case: where, total, values: [total], place: null }) as Analysis["groups"][number];
const lines = (panels: ReturnType<typeof panelsOf>) =>
  panels.map(({ pathway, lines }) => [pathway, lines.map(({ key, points }) => [key, points.map(({ place, value }) => [place.year, value])])]);

test("one line for each pathway, in the order of the years", () => {
  const groups = [group("early", "early_2040", 2), group("early", "early_2030", 1), group("late", "late_2040", null)];
  assert.deepEqual(lines(panelsOf({ groups, years, is_sum: true }, true)), [[null, [["early", [[2030, 1], [2040, 2]]], ["late", [[2040, null]]]]]]);
});

test("a panel for each pathway with its technologies", () => {
  const groups = [group("gas", "early_2030", 5), group("gas", "late_2040", 7)];
  assert.deepEqual(lines(panelsOf({ groups, years, is_sum: true }, false)), [
    ["late", [["gas", [[2040, 7]]]]],
    ["early", [["gas", [[2030, 5], [2040, 0]]]]],
  ]);
  // A price that is not there is not zero.
  assert.deepEqual(lines(panelsOf({ groups, years, is_sum: false }, false))[1], ["early", [["gas", [[2030, 5], [2040, null]]]]]);
});

test("several years are periods, or those of several networks", () => {
  const networks = (...all: [number | null, number[]][]) => all.map(([year, periods]) => ({ year, periods })) as OpenNetwork[];
  assert.ok(haveYears(networks([null, [2030, 2040]])));
  assert.ok(haveYears(networks([2030, []], [2040, []])));
  assert.ok(!haveYears(networks([2030, []], [null, []])));
});
