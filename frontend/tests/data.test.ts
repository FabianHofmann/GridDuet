import assert from "node:assert/strict";
import { test } from "node:test";
import { readCountries, readKinds, readTechnologies, usualColumn } from "../src/features/data/options.ts";

test("countries are codes with commas between them", () => {
  assert.deepEqual(readCountries(" DE, fr;AT "), ["DE", "fr", "AT"]);
  assert.equal(readCountries(" , "), null);
});

test("the column called country comes first", () => {
  const land = { name: "land", countries: ["DE"] };
  assert.equal(usualColumn({ country_columns: [land, { name: "country", countries: ["DE"] }] }), "country");
  assert.equal(usualColumn({ country_columns: [land] }), "land");
  assert.equal(usualColumn({ country_columns: [] }), "country");
});

test("only what differs from the usual technology is sent", () => {
  const carriers = [
    { carrier: "gas", technology: null },
    { carrier: "coal", technology: "coal" },
  ];
  assert.equal(readTechnologies(carriers, { coal: "coal" }), null);
  // A carrier that is gone would be refused.
  assert.deepEqual(readTechnologies(carriers, { gas: "CCGT", coal: null, old: "oil" }), { gas: "CCGT", coal: null });
});

test("all kinds are no choice", () => {
  assert.equal(readKinds(["a", "b"], new Set()), null);
  assert.deepEqual(readKinds(["a", "b"], new Set(["a"])), ["b"]);
});
