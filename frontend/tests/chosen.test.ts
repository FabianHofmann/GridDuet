import assert from "node:assert/strict";
import test from "node:test";
import type { Item, SelectedGroup } from "../src/core/generated.ts";
import { chosenOf } from "../src/features/results/chosen.ts";

const part = (type: string, name: string, composite?: string) =>
  ({ type, name, values: {}, ...(composite ? { composite } : {}) }) as unknown as Item;
const pump = part("Link", "pump", "plant");
const heat = part("Bus", "heat", "plant");
const homes = part("Load", "homes");
const items = [pump, heat, homes];

const picked = (selection: Item[], selected_groups: SelectedGroup[] = [], alone = selection) => ({
  selection,
  selected_groups,
  selected_components: alone,
});

test("a composite with all of its parts is one element", () => {
  const { refs, name } = chosenOf(picked([pump, homes, heat]), items);
  assert.deepEqual(refs, [{ type: "Composite", name: "plant" }, { type: "Load", name: "homes" }]);
  assert.equal(name, "plant and homes");
});

test("a part alone, or as a member of another group, is a component", () => {
  assert.deepEqual(chosenOf(picked([pump]), items).refs, [{ type: "Link", name: "pump" }]);
  const group = { group: "carrier", label: "heat" };
  assert.equal(chosenOf(picked([pump, heat], [group], []), items).refs?.length, 2);
});

test("each composite of a type is one element", () => {
  const typed = (type: string, name: string, composite: string) =>
    ({ ...part(type, name, composite), composite_type: "heat_plant" }) as Item;
  const plants = [typed("Link", "a pump", "a"), typed("Bus", "a heat", "a"), typed("Link", "b pump", "b")];
  const group = { group: "composite_type", label: "heat_plant" };
  assert.deepEqual(chosenOf(picked(plants, [group], []), plants), {
    refs: [{ type: "Composite", name: "a" }, { type: "Composite", name: "b" }],
    name: "heat_plant",
  });
});

test("a mix is called by what was picked", () => {
  const groups = [
    { group: "carrier", label: "heat" },
    { group: "composite", label: "plant" },
  ];
  const mix = chosenOf(picked([pump, heat, homes], groups, [homes]), items);
  assert.equal(mix.name, "heat, plant and homes");
  assert.equal(mix.refs?.length, 2);
  const more = ["a", "b", "c", "d"].map((name) => part("Load", name));
  assert.equal(chosenOf(picked(more), more).name, "a, b and 2 more");
  assert.deepEqual(chosenOf(picked([]), items), { refs: null, name: "Whole network" });
});
