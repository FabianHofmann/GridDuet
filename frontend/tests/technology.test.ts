import assert from "node:assert/strict";
import { test } from "node:test";
import type { Item } from "../src/core/generated.ts";
import { find, typicalFactor } from "../src/core/technology.ts";
import { storesOfCarbon } from "../src/features/optimization/emissions.ts";

test("fuels are known by their names", () => {
  const names = ["lignite", "hard coal", "CCGT", "biogas", "gas CCS", "wind"];
  assert.deepEqual(names.map(typicalFactor), [0.407, 0.336, 0.198, null, null, null]);
  assert.deepEqual(["natural_gas", "heavy_oil"].map(typicalFactor), [0.198, 0.257]);
  const clean = ["coal_CCS", "green gas", "synthetic gas", "H2 OCGT", "hydrogen CCGT", "charcoal"];
  assert.deepEqual(clean.map(typicalFactor), clean.map(() => null));
});

test("one list knows the colours and the pictures", () => {
  assert.equal(find("electric boiler", "color"), find("heat", "color"));
  assert.equal(find("gas boiler", "color"), find("gas", "color"));
  assert.equal(find("gas boiler", "picture"), "heat");
  assert.equal(find("Photovoltaik", "picture"), "sun");
  assert.equal(find("H2 Electrolysis", "picture"), null);
  assert.equal(find("Heizöl", "picture"), "oil");
});

const item = (type: string, name: string, values: Item["values"]) => ({ type, name, values }) as unknown as Item;
const europe = (factor?: number) => [
  item("Carrier", "co2", factor === undefined ? {} : { co2_emissions: factor }),
  item("Bus", "gas", { carrier: "gas" }),
  item("Bus", "town", {}),
  item("Bus", "air", { carrier: "co2" }),
  item("Store", "air", { bus: "air", carrier: "co2" }),
  item("Store", "gas", { bus: "gas", carrier: "gas" }),
  item("Link", "plant", { bus0: "gas", bus1: "town", bus2: "air" }),
];

test("a store of CO2 tells that the fuels must not count as well", () => {
  assert.deepEqual(storesOfCarbon(europe(-1)), { carriers: ["co2"], isCounted: true });
  assert.deepEqual(storesOfCarbon(europe()), { carriers: ["co2"], isCounted: false });
  assert.deepEqual(storesOfCarbon(europe(-1).slice(0, -1)).carriers, []);
});
