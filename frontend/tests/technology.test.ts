import assert from "node:assert/strict";
import { test } from "node:test";
import type { Item } from "../src/core/generated.ts";
import { find, typicalFactor } from "../src/core/technology.ts";
import { storesOfCarbon } from "../src/features/optimization/emissions.ts";

test("fuels are known by their names", () => {
  const names = ["lignite", "hard coal", "CCGT", "biogas", "gas CCS", "wind"];
  assert.deepEqual(names.map(typicalFactor), [0.407, 0.336, 0.198, null, null, null]);
  assert.deepEqual(["natural_gas", "heavy_oil", "gasoil", "greenfield gas"].map(typicalFactor), [0.198, 0.257, 0.257, 0.198]);
  const clean = ["coal_CCS", "green gas", "synthetic gas", "H2 OCGT", "hydrogen CCGT", "charcoal", "GasCCS", "e-methane", "methanation"];
  assert.deepEqual(clean.map(typicalFactor), clean.map(() => null));
});

test("one list knows the colours and the pictures", () => {
  assert.equal(find("electric boiler", "color"), find("heat", "color"));
  assert.equal(find("gas boiler", "color"), find("gas", "color"));
  assert.equal(find("gas boiler", "picture"), "heat");
  assert.equal(find("Photovoltaik", "picture"), "sun");
  assert.equal(find("H2 Electrolysis", "picture"), null);
  assert.equal(find("Heizöl", "picture"), "oil");
  assert.equal(find("offshore gas", "picture"), "flame");
  assert.equal(find("wind_offshore", "color"), find("offwind-ac", "color"));
  assert.notEqual(find("Windhoek diesel", "picture"), "wind");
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

test("a store of CO2 tells which fuels must not count as well", () => {
  assert.deepEqual(storesOfCarbon(europe(-1)), { carriers: ["co2"], isCounted: true, tracked: ["gas"] });
  assert.deepEqual(storesOfCarbon(europe()), { carriers: ["co2"], isCounted: false, tracked: [] });
  assert.deepEqual(storesOfCarbon(europe(-1).slice(0, -1)).carriers, []);
});

test("only fuels that all bring their CO2 to the store are left out", () => {
  const tracked = (...more: Item[]) => storesOfCarbon([...europe(-1), ...more]).tracked;
  // This plant burns gas in another place, and brings nothing to the store.
  assert.deepEqual(tracked(item("Generator", "old", { bus: "town", carrier: "gas" })), []);
  assert.deepEqual(tracked(item("Generator", "coal", { bus: "town", carrier: "coal" })), ["gas"]);
  // Through a pipeline, gas from elsewhere gets there as well.
  const field = [item("Bus", "field", { carrier: "gas" }), item("Generator", "well", { bus: "field", carrier: "gas" })];
  assert.deepEqual(tracked(...field), []);
  assert.deepEqual(tracked(...field, item("Link", "pipe", { bus0: "field", bus1: "gas" })), ["gas"]);
  // What a plant takes besides its fuel is no fuel.
  const power = item("Generator", "sun", { bus: "town", carrier: "solar" });
  const plant = item("Link", "capture", { bus0: "gas", bus1: "town", bus2: "air", bus3: "town", efficiency3: -0.1 });
  assert.deepEqual(tracked(power, plant), ["gas"]);
});

test("a store of CO2 that is kept out of the air is no reason to leave out a fuel", () => {
  const kept = europe().map((each) =>
    each.name === "co2" || each.name === "air" ? ({ ...each, values: { ...each.values, ...(each.type === "Store" && { carrier: "co2 stored" }) } } as Item) : each,
  );
  assert.deepEqual(storesOfCarbon(kept).carriers, []);
  // One that takes CO2 out of the air gives nothing to it.
  const dac = [...europe(-1).slice(0, -1), item("Link", "DAC", { bus0: "town", bus1: "kept", bus2: "air", efficiency2: -1 })];
  assert.deepEqual(storesOfCarbon(dac).carriers, []);
});
