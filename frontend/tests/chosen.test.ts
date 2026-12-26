import assert from "node:assert/strict";
import test from "node:test";
import type { Item } from "../src/core/generated.ts";
import { chosenOf } from "../src/features/results/chosen.ts";

const part = (type: string, name: string, composite?: string) =>
  ({ type, name, values: {}, ...(composite ? { composite } : {}) }) as unknown as Item;
const pump = part("Link", "pump", "plant");
const heat = part("Bus", "heat", "plant");
const homes = part("Load", "homes");
const items = [pump, heat, homes];

test("a composite with all of its parts is one element", () => {
  const { refs, name } = chosenOf({ selection: [pump, homes, heat], selected_group: null }, items);
  assert.deepEqual(refs, [{ type: "Composite", name: "plant" }, { type: "Load", name: "homes" }]);
  assert.equal(name, "2 elements");
});

test("a part alone, or as a member of another group, is a component", () => {
  assert.deepEqual(chosenOf({ selection: [pump], selected_group: null }, items).refs, [
    { type: "Link", name: "pump" },
  ]);
  const group = { group: "carrier", label: "heat" };
  assert.equal(chosenOf({ selection: [pump, heat], selected_group: group }, items).refs?.length, 2);
});
