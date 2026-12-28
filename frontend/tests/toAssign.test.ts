import assert from "node:assert/strict";
import { test } from "node:test";
import type { Selection } from "../src/core/generated.ts";
import { toAssign } from "../src/features/explorer/toAssign.ts";

const bus = { type: "Bus", name: "heat" } as const;
const pump = { type: "Link", name: "pump" } as const;
const wind = { type: "Generator", name: "wind" } as const;
const carrier = { type: "Carrier", name: "AC" } as const;

const names = (group: string | null, single: Selection["selected_components"] = []) =>
  toAssign({
    selection: [bus, pump, wind, carrier],
    selected_groups: group ? [{ group, label: "x" }] : [],
    selected_components: single,
  }).map(({ name }) => name);

test("an energy carrier brings its buses, and what is there follows them", () => {
  assert.deepEqual(names("bus_carrier"), ["heat"]);
  assert.deepEqual(names("bus"), ["heat"]);
  assert.deepEqual(names("bus_carrier", [wind]), ["heat", "wind"]);
});

test("other groups and components are assigned as they are", () => {
  assert.deepEqual(names("carrier"), ["heat", "pump", "wind"]);
  assert.deepEqual(names(null, [wind]), ["heat", "pump", "wind"]);
});
