import assert from "node:assert/strict";
import test from "node:test";
import type { Item } from "../src/core/generated.ts";
import { coordinatesOf, locate } from "../src/core/places.ts";
import { sketch } from "../src/core/sketch.ts";
import { arrange } from "../src/features/map/arrange.ts";

const item = (type: string, name: string, values: Item["values"] = {}, composite?: string) =>
  ({ type, name, values, ...(composite ? { composite, composite_type: "Kind" } : {}) }) as unknown as Item;
const link = (name: string, bus0: string, bus1: string, composite?: string) =>
  item("Link", name, { bus0, bus1 }, composite);
const storage = (name: string, bus: string) => [
  item("Bus", `${name} h2`, {}, name),
  link(`${name} electrolysis`, bus, `${name} h2`, name),
];
const cities = [item("Bus", "west", { x: 6, y: 50 }), item("Bus", "east", { x: 12, y: 52 })];
const network = [...cities, ...storage("S1", "west"), ...storage("S2", "east")];

const draw = (items: Item[]) => {
  const drawn = arrange(sketch(items, null, new Map(), () => true));
  return {
    ...drawn,
    dots: drawn.buses.map(({ name }) => name).sort(),
    texts: drawn.badges.map(({ bus, elements }) => `${bus.name}: ${elements.map(({ name }) => name).join()}`).sort(),
    lines: drawn.branches.map(({ from, to }) => `${from} > ${to}`),
  };
};

test("a composite between the insides of two others is half way between them", () => {
  const drawn = draw([...network, link("pipe", "S1 h2", "S2 h2", "Pipe")]);
  assert.deepEqual(drawn.dots, ["Composite/Pipe", "east", "west"]);
  assert.deepEqual(drawn.byName.get("Composite/Pipe")!.position, [9, 51]);
  assert.deepEqual(drawn.texts, ["east: S2", "west: S1"]);
  assert.deepEqual(drawn.lines, ["Composite/S1 > Composite/Pipe", "Composite/Pipe > Composite/S2"]);
  assert.equal(drawn.unplaced, 0);
});

test("a composite from a bus to the inside of another one is not only at that bus", () => {
  const drawn = draw([...network, link("line", "west", "S2 h2", "Feeder")]);
  assert.deepEqual(drawn.byName.get("Composite/Feeder")!.position, [9, 51]);
  assert.deepEqual(drawn.lines, ["west > Composite/Feeder", "Composite/Feeder > Composite/S2"]);
});

test("a composite at a composite at a bus is at that bus, too", () => {
  const twins = [...cities, ...storage("S1", "west"), ...storage("S2", "west")];
  const drawn = draw([...twins, link("pipe", "S1 h2", "S2 h2", "Pipe")]);
  assert.deepEqual(drawn.dots, ["east", "west"]);
  assert.deepEqual(drawn.texts, ["west: Pipe", "west: S1", "west: S2"]);
  assert.deepEqual(drawn.lines, []);
});

test("what has no place is counted", () => {
  const drawn = draw([
    item("Bus", "nowhere", { x: 400000, y: 0 }),
    item("Bus", "west", { x: 6, y: 50 }),
    link("a", "A in", "B in", "Pipe"),
    item("Bus", "A in", {}, "A"),
    item("Bus", "B in", {}, "B"),
  ]);
  assert.deepEqual(drawn.dots, ["west"]);
  assert.equal(drawn.unplaced, 4);
});

test("composites with only composites around have coordinates in the schematic", () => {
  const { spots } = sketch([...network, link("pipe", "S1 h2", "S2 h2", "Pipe")], null, new Map(), () => true);
  assert.deepEqual(locate(spots, coordinatesOf).points.get("Composite/Pipe"), [9, 51]);
});

test("each bus of a place is listed with what is at it, also where the map groups them", () => {
  const names = ["ac", "h2", "gas", "heat"];
  const drawn = draw([
    ...names.map((name) => item("Bus", name, { x: 6, y: 50 })),
    ...[1, 2, 3, 4, 5].map((i) => item("Generator", `g${i}`, { bus: "gas" })),
    link("boiler", "gas", "heat"),
    ...storage("S1", "ac"),
  ]);
  assert.equal(drawn.buses.length, 1);
  const sites = drawn.sites.get("6,50")!.map(({ element, attached }) => [
    element.name,
    attached.map(({ name }) => name).join(),
  ]);
  assert.deepEqual(sites, [["ac", "S1"], ["h2", ""], ["gas", "g1,g2,g3,g4,g5,boiler"], ["heat", ""]]);
});
