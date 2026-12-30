import assert from "node:assert/strict";
import test from "node:test";
import { capacitiesOf, changesOf, freeName, holdsVoltage, keepsDispatch, keysOf, renamed, renamedIn, startsFrom, toArguments, without, withCapacities, withChange, withKind, withoutChange, type Change, type Stage } from "../src/features/optimization/workflow.ts";

const double: Change = { how: "scale", type: "Load", attribute: "p_set", names: null, value: 2 };

test("the capacities of the stage before are chosen again, kept, or a minimum", () => {
  const stage: Stage = { name: "a", handover: { p: "set" } };
  assert.equal(capacitiesOf(stage), "again");
  const kept = withCapacities(stage, "set");
  assert.deepEqual(kept.handover, { p: "set", p_nom: "set", s_nom: "set", e_nom: "set" });
  assert.equal(capacitiesOf(withCapacities(kept, "min")), "min");
  assert.deepEqual(withCapacities(kept, "again").handover, { p: "set" });
  assert.equal(capacitiesOf({ name: "a", handover: { p_nom: "set" } }), "own");
});

test("a change for some components is merged with that for all", () => {
  const all = ["a", "b", "c"];
  const once = withChange({ name: "s" }, double, all);
  assert.deepEqual(once.scale, { Load: { p_set: 2 } });
  const twice = withChange(once, { ...double, names: ["b"], value: 3 }, all);
  assert.deepEqual(twice.scale, { Load: { p_set: { a: 2, b: 3, c: 2 } } });
  assert.deepEqual(changesOf(twice).map(({ names, value }) => [names, value]), [[["a", "c"], 2], [["b"], 3]]);
  const left = withoutChange(twice, changesOf(twice)[0]!);
  assert.deepEqual(left.scale, { Load: { p_set: { b: 3 } } });
  assert.deepEqual(toArguments([withoutChange(left, changesOf(left)[0]!)]), { stages: [{ name: "s" }] });
  assert.deepEqual(withChange({ name: "s" }, { ...double, names: all }, all).scale, { Load: { p_set: 2 } });
});

test("a power flow gets the dispatch, and loses what it cannot have", () => {
  const stage: Stage = { name: "s", overrides: [{}], options: { linearized_unit_commitment: true, snapshots: { first: "2030" } } };
  const flow = withKind(stage, "power_flow", false);
  assert.ok(keepsDispatch(flow) && holdsVoltage(flow));
  assert.equal(flow.overrides, undefined);
  assert.deepEqual(changesOf(flow), []);
  const back = withKind({ ...flow, options: stage.options }, "optimize", false);
  assert.equal(back.run, undefined);
  assert.equal(holdsVoltage(back), false);
  assert.deepEqual(back.options, { snapshots: { first: "2030" } });
  assert.equal(withKind(stage, "power_flow", true).handover?.p, undefined);
});

test("stages keep what they start from when one is renamed or removed", () => {
  const stages: Stage[] = [{ name: "a" }, { name: "b", handover: { p: "set" } }, { name: "c", after: "a" }, { name: "d" }];
  assert.equal(renamed(stages, 0, "b"), null);
  assert.equal(renamed(stages, 0, "x")![2]!.after, "x");
  assert.deepEqual(startsFrom(stages), [null, "a", "a", "c"]);
  assert.deepEqual(without(stages, 1), [{ name: "a" }, { name: "c" }, { name: "d" }]);
  assert.deepEqual(without(stages, 2), [{ name: "a" }, { name: "b", handover: { p: "set" } }, { name: "d", after: "a" }]);
  assert.deepEqual(toArguments(without(stages, 0)).stages!.map(({ name, after, handover }) => [name, after, handover]), [
    ["b", undefined, undefined],
    ["c", undefined, undefined],
    ["d", undefined, undefined],
  ]);
  assert.equal(freeName([{ name: "stage 2" }]), "stage 3");
});

test("a stage keeps its key when it gets a new name", () => {
  const [a, b, c] = ["a", "b", "c"].map((name): Stage => ({ name }));
  assert.deepEqual(renamedIn([a, b], [a, c]), ["b", "c"]);
  assert.equal(renamedIn([a, b], [b, a]), null);
  assert.equal(renamedIn([a, b], [a]), null);
  assert.deepEqual(keysOf([a, c], { c: "b" }), ["a", "b"]);
  assert.deepEqual(keysOf([c, b], { c: "b" }), ["b", "b'"]);
});
