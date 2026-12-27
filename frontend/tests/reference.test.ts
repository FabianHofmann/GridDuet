import assert from "node:assert/strict";
import { test } from "node:test";
import type { ShapeFile } from "../src/core/generated.ts";
import { columnFor, INSIDE, nameOf, usualReference } from "../src/features/shapes/reference.ts";

test("a new column does not take the place of another one", () => {
  assert.equal(columnFor("Bidding zones (2024)", ["Bus"]), "bidding_zones_2024");
  assert.equal(columnFor("country", ["Bus", "country"]), "new_country");
  assert.equal(columnFor("shapes", []), "area");
  assert.equal(columnFor("2030", []), "area");
  assert.equal(columnFor("links north", []), "area_links_north");
});

test("each property suggests what its values name", () => {
  const property = (name: string, examples: string[], count: number) => ({
    name,
    examples,
    distinct: 4,
    matches: count ? [{ refers_to: "Bus", count }] : [],
  });
  const file: ShapeFile = {
    total: 4,
    skipped: 0,
    buses: 4,
    buses_inside: 3,
    references: ["Bus"],
    properties: [property("town", ["Bonn"], 4), property("code", ["B"], 1), property("id", ["1", "2"], 4)],
    suggested: { name_property: "code", refers_to: "" },
  };
  assert.equal(nameOf(usualReference(file, "town")), "Bus");
  assert.equal(usualReference(file, "code"), INSIDE);
  assert.equal(usualReference(file, "id"), INSIDE);
});
