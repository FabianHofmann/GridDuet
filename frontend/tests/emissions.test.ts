import assert from "node:assert/strict";
import { test } from "node:test";
import { typicalFactor } from "../src/features/optimization/emissions.ts";

test("fuels are known by their names", () => {
  const names = ["lignite", "hard coal", "CCGT", "biogas", "gas CCS", "wind"];
  assert.deepEqual(names.map(typicalFactor), [0.407, 0.336, 0.198, null, null, null]);
  assert.deepEqual(["natural_gas", "heavy_oil"].map(typicalFactor), [0.198, 0.257]);
  const clean = ["coal_CCS", "green gas", "synthetic gas", "H2 OCGT", "hydrogen CCGT", "charcoal"];
  assert.deepEqual(clean.map(typicalFactor), clean.map(() => null));
});
