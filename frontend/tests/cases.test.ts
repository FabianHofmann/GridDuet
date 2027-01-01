import assert from "node:assert/strict";
import { test } from "node:test";
import { between, caseChoices, pickCase } from "../src/core/cases";
import type { AnalysisChoices, OpenNetwork, SessionState, ShownCases, SweepInfo } from "../src/core/generated";
import { byCase, casesOf, forReport, isSame, ofOneNetwork, references } from "../src/features/results/analysis/compared";

type Metric = AnalysisChoices["metrics"][number];
const supply = { label: "Supply", adds_up_over_periods: true } as Metric;
const capacity = { label: "Capacity", adds_up_over_periods: false } as Metric;
const both: ShownCases = { networks: [1], runs: [], scenarios: ["calm", "windy"], expected: true, periods: [2030, 2040], total: true, difference: null, reference: null };

test("a click shows one case, and with Ctrl it joins the others", () => {
  assert.deepEqual(pickCase(["calm", "windy"], "calm", false), ["calm"]);
  assert.deepEqual(pickCase(["calm"], "windy", true), ["calm", "windy"]);
  assert.deepEqual(pickCase(["calm", "windy"], "calm", true), ["windy"]);
});

test("bars show all chosen cases", () => {
  assert.deepEqual(casesOf(both, "bars", supply), { cases: both, note: null, problem: null });
});

test("the sum of all periods has no place over time", () => {
  assert.equal(casesOf(both, "time", supply).cases.total, false);
  const alone = { ...both, periods: [] };
  assert.match(casesOf(alone, "time", supply).problem!, /Choose a period/);
  assert.match(casesOf(alone, "bars", capacity).problem!, /does not add up/);
});

test("the same values in all cases are noticed", () => {
  const group = { key: "gas", label: "gas", color: "", place: null, total: 90, values: [90] };
  assert.ok(isSame([{ ...group, case: "calm" }, { ...group, case: "windy", total: 90.00000001 }]));
  assert.ok(!isSame([{ ...group, case: "calm" }, { ...group, case: "windy", total: 50, values: [50] }]));
});

test("a map has room for one case and says which", () => {
  const { cases, note } = casesOf(both, "map", supply);
  assert.deepEqual(cases, { networks: [1], runs: [], scenarios: ["calm"], expected: false, periods: [2030], total: false, difference: null, reference: null });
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

test("the values of other networks can be subtracted from those of the first", () => {
  const networks = [
    { id: 1, name: "Base" },
    { id: 2, name: "Coal exit" },
  ] as OpenNetwork[];
  const several = { ...both, networks: [2, 1] };
  assert.deepEqual(references(several, networks)[0], { key: "network", name: "Coal exit" });
  assert.match(casesOf(several, "map", supply, networks).note!, /Coal exit, calm, 2030/);
  assert.deepEqual(ofOneNetwork({ ...several, difference: "network" }), { ...both, networks: [], difference: null });
});

test("a network without results stays chosen", () => {
  const cases: ShownCases = { networks: [1, 2], runs: [], scenarios: [], expected: false, periods: [], total: false, difference: "network", reference: null };
  const network = { name: "", path: null, scenarios: [], periods: [] };
  const session = {
    network: { id: 1 },
    networks: [{ ...network, id: 1 }, { ...network, id: 2, scenarios: ["calm"] }],
    parts: { scenarios: [], periods: [], scenario: null, period: null, cases },
    results: { scenarios: [], periods: [], cases: { ...cases, networks: [1], difference: null } },
  } as unknown as SessionState;
  const found = caseChoices(session, true);
  assert.deepEqual(found.cases, cases);
  // Its scenarios have no results to show.
  assert.deepEqual(found.scenarios, []);
});

test("a comparison is called by what differs", () => {
  const at = (scenario: string | null, period: number | null, network: number | null = null) => ({ network, scenario, period });
  assert.equal(between(at("calm", 2030), at("windy", 2030), null), "from calm to windy (2030)");
  assert.equal(between(at(null, 2030), at(null, 2050), null), "from 2030 to 2050");
  assert.equal(between(at("calm", null), at("calm", null), ["Base", "Exit"]), "from Base to Exit (calm)");
  assert.equal(between(at(null, null), at("calm", null), ["Base", "Exit"]), "from Base to Exit, calm");
});

const sweep = {
  title: "CO2 limit",
  runs: [
    { name: "20", value: 20, status: "solved", message: "" },
    { name: "10", value: 10, status: "solved", message: "" },
    { name: "0", value: 0, status: "failed", message: "" },
  ],
} as unknown as SweepInfo;

test("the chart over the runs has all of them, unless some were chosen", () => {
  const one = { ...both, runs: ["10"] };
  const { cases, note } = casesOf(one, "runs", supply, [], sweep);
  assert.deepEqual(cases.runs, ["10", "20"]);
  assert.deepEqual([cases.scenarios, cases.periods], [["calm"], [2030]]);
  assert.match(note!, /shows calm, 2030$/);
  const alone = { ...one, scenarios: [], expected: false, periods: [], total: false, runs: ["20", "10"], difference: "run" as const };
  assert.deepEqual(casesOf(alone, "runs", supply, [], sweep), { cases: alone, note: null, problem: null });
  // The difference of two runs is one map, and without it there is room for one.
  assert.deepEqual(casesOf(alone, "map", supply, [], sweep), { cases: alone, note: null, problem: null });
  assert.deepEqual(casesOf({ ...alone, difference: null }, "map", supply, [], sweep).cases.runs, ["20"]);
  assert.deepEqual(casesOf({ ...alone, runs: ["20", "10", "0"] }, "map", supply, [], sweep).cases.runs, ["20"]);
  assert.deepEqual(references(alone, [], sweep), [{ key: "run", name: "CO2 limit 20" }]);
  assert.deepEqual(ofOneNetwork(alone).runs, []);
});

test("a chart in a report keeps several networks or runs, and else follows each run", () => {
  const none = { networks: [1], runs: ["20"], scenarios: ["a"], expected: false, periods: [], total: false, difference: null, reference: null };
  assert.equal(forReport(none, "bars"), null);
  const runs = { ...none, runs: ["20", "10"], difference: "run" as const };
  assert.deepEqual(forReport(runs, "runs"), { ...runs, networks: [] });
  const networks = { ...none, networks: [1, 2], reference: 2, difference: "network" as const };
  // One of them can show a run.
  assert.deepEqual(forReport(networks, "time"), networks);
  assert.equal(forReport(networks, "days"), null);
  const periods = { ...none, networks: [1], periods: [2030, 2040] };
  assert.deepEqual(forReport(periods, "years")!.networks, [1]);
  assert.deepEqual(forReport({ ...periods, runs: ["a", "b"] }, "years")!.networks, [1]);
  assert.deepEqual(forReport(periods, "bars")!.networks, []);
  assert.deepEqual(forReport({ ...none, scenarios: ["a", "b"] }, "bars")!.networks, []);
});
