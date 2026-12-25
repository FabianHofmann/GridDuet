import assert from "node:assert/strict";
import test from "node:test";
import { countCarriers, resolve, withCarriers, withThose } from "../src/core/carriers.ts";
import type { Item } from "../src/core/generated.ts";
import type { Kind } from "../src/core/preview.ts";

const item = (type: string, name: string, values: Item["values"] = {}) =>
  ({ type, name, values }) as unknown as Item;
const items = [
  item("Carrier", "H2"),
  // The default is left out, which is AC.
  item("Bus", "town"),
  item("Bus", "city"),
  item("Bus", "tank", { carrier: "H2" }),
  item("Bus", "air", { carrier: "co2" }),
  item("Load", "homes", { bus: "town" }),
  item("Load", "trucks", { bus: "tank" }),
  item("Line", "wire", { bus0: "town", bus1: "city" }),
  item("Link", "electrolyser", { bus0: "town", bus1: "tank" }),
  item("Link", "gas plant", { bus0: "tank", bus1: "town", bus2: "air" }),
];
const draw = (carriers: string[] | null, proposed: string[] = []) =>
  withCarriers(items, carriers, new Map(proposed.map((key) => [key, "changed" as Kind]))).map(
    ({ name }) => name,
  );

test("the carriers of the buses are counted", () => {
  assert.deepEqual([...countCarriers(items)], [["AC", 2], ["H2", 1], ["co2", 1]]);
});

test("only what is at or between the chosen carriers is drawn", () => {
  assert.deepEqual(draw(["AC"]), ["H2", "town", "city", "homes", "wire"]);
  assert.deepEqual(draw(["H2"]), ["H2", "tank", "trucks"]);
  assert.deepEqual(draw(["AC", "H2"]).slice(-3), ["wire", "electrolyser", "gas plant"]);
  assert.equal(draw(null).length, items.length);
});

test("what the agent proposes is always drawn, with its buses", () => {
  const drawn = draw(["co2"], ["Link/electrolyser"]);
  for (const name of ["town", "tank", "electrolyser", "air"]) assert.ok(drawn.includes(name));
  assert.ok(!drawn.includes("city"));
});

test("carriers that are gone do not leave an empty drawing", () => {
  assert.equal(resolve(["steam"], ["AC", "H2"]), null);
  assert.equal(resolve(["H2", "AC"], ["AC", "H2"]), null);
  assert.deepEqual(resolve(["H2", "steam"], ["AC", "H2"]), ["H2"]);
});

test("a hidden component brings only the carriers that it needs", () => {
  const add = (carriers: string[], type: Item["type"], name: string) =>
    withThose(items, [{ type, name }], carriers);
  assert.deepEqual(add(["co2"], "Load", "trucks"), ["co2", "H2"]);
  assert.deepEqual(add(["co2"], "Link", "electrolyser"), ["co2", "AC", "H2"]);
  // It is drawn between two of its three buses, so the third one can stay hidden.
  assert.deepEqual(add(["AC", "H2"], "Link", "gas plant"), ["AC", "H2"]);
  assert.deepEqual(add(["AC"], "Link", "gas plant"), ["AC", "H2"]);
});
