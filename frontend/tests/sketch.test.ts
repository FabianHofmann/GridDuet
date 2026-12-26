import assert from "node:assert/strict";
import test from "node:test";
import type { Item } from "../src/core/generated.ts";
import type { Kind } from "../src/core/preview.ts";
import { sketch, type Sketch } from "../src/core/sketch.ts";

const item = (type: string, name: string, values: Item["values"] = {}, composite?: string) =>
  ({ type, name, values, ...(composite ? { composite, composite_type: "Kind" } : {}) }) as unknown as Item;
const battery = (name: string) => [
  item("Bus", `${name} dc`, { carrier: "dc" }, name),
  item("Store", `${name} store`, { bus: `${name} dc` }, name),
  item("Link", `${name} charger`, { bus0: "city", bus1: `${name} dc` }, name),
];
const plant = [
  item("Bus", "water", { carrier: "water" }, "plant"),
  item("Link", "pump", { bus0: "city", bus1: "water" }, "plant"),
  item("Link", "outlet", { bus0: "water", bus1: "heat" }, "plant"),
];
const town = [
  item("Bus", "city"),
  item("Bus", "heat", { carrier: "heat" }),
  item("Load", "homes", { bus: "city" }),
];
const network = [...town, ...["A", "B", "C"].flatMap(battery), ...plant];

const draw = (items: Item[], open: string[] = [], carriers: string[] | null = null, kinds = new Map<string, Kind>()) =>
  sketch(items, carriers, kinds, (name) => !open.includes(name));
const spots = ({ spots }: Sketch) => spots.map(({ id }) => id);
const at = (drawing: Sketch, id: string) => drawing.at.get(id)?.map(({ name }) => name);
const links = ({ links }: Sketch) => links.map(({ from, to }) => `${from} > ${to}`);

test("composites at one bus are listed there, and one between two buses is on its own", () => {
  const drawing = draw(network);
  assert.deepEqual(spots(drawing), ["city", "heat", "Composite/plant"]);
  assert.deepEqual(at(drawing, "city"), ["homes", "A", "B", "C"]);
  assert.deepEqual(links(drawing), ["city > Composite/plant", "Composite/plant > heat"]);
  assert.equal(drawing.frames.length, 0);
});

test("what is connected to a bus inside stays, and is connected to the composite", () => {
  const drawing = draw([
    ...network,
    item("Load", "fan", { bus: "A dc" }),
    item("Link", "cable", { bus0: "A dc", bus1: "heat" }),
    item("Line", "loop", { bus0: "B dc", bus1: "B dc" }),
  ]);
  assert.deepEqual(at(drawing, "Composite/A"), ["fan"]);
  assert.deepEqual(at(drawing, "Composite/B"), ["loop"]);
  assert.deepEqual(at(drawing, "city"), ["homes", "C"]);
  assert.ok(links(drawing).includes("Composite/A > heat"));
  assert.equal(drawing.spotOf("A dc"), "Composite/A");
});

test("an open composite has a frame, and everything is drawn as without composites", () => {
  const drawing = draw(network, ["plant"]);
  assert.deepEqual(drawing.frames, [{ ...drawing.frames[0]!, id: "Composite/plant", inside: ["water"], canFold: true }]);
  assert.deepEqual(links(drawing), ["city > water", "water > heat"]);
  assert.deepEqual([...drawing.folded], ["A", "B", "C"]);
});

test("energy carriers count where a composite is connected to the network", () => {
  // Like a link, it needs both of its buses.
  assert.deepEqual(spots(draw(network, [], ["AC"])), ["city"]);
  assert.deepEqual(spots(draw(network, [], ["AC", "heat"])), ["city", "heat", "Composite/plant"]);
  // Only what is inside is wanted, so it cannot be hidden.
  assert.deepEqual(spots(draw(network, [], ["water"])), ["water"]);
  assert.deepEqual(draw(network, [], ["water"]).frames.map(({ canFold }) => canFold), [false]);
});

test("composites that are connected to each other are both drawn", () => {
  const pair = [
    item("Bus", "a", {}, "first"),
    item("Bus", "b", {}, "second"),
    item("Link", "ab", { bus0: "a", bus1: "b" }, "first"),
  ];
  const drawing = draw(pair);
  assert.deepEqual(spots(drawing), ["Composite/second"]);
  assert.deepEqual(at(drawing, "Composite/second"), ["first"]);
});
