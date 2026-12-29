import assert from "node:assert/strict";
import test from "node:test";
import { focusOf, movedCarriers, networkOf } from "../src/core/standout.ts";
import type { Item } from "../src/core/generated.ts";
import { arrange } from "../src/features/map/arrange.ts";
import { GAP_OF_ARROWS, LOOP, along, beside, bundle, flowWidth, loadsOf, measure, paceOf, speedOf } from "../src/features/map/lanes.ts";
import { byTechnology, pictureOf } from "../src/features/map/technology.ts";

const item = (type: string, name: string, values: Item["values"] = {}) => ({ type, name, values }) as unknown as Item;
const PLACES = { west: { x: 6, y: 50 }, east: { x: 12, y: 52 } };
const CARRIERS = ["AC", "H2", "gas", "heat"];
const buses = Object.entries(PLACES).flatMap(([place, at]) =>
  CARRIERS.map((carrier) => item("Bus", `${place} ${carrier}`, { ...at, carrier })),
);
const link = (name: string, bus0: string, bus1: string, p_nom = 1, carrier = "") =>
  item("Link", name, { bus0, bus1, p_nom, carrier });
const network = [
  ...buses,
  item("Line", "line", { bus0: "west AC", bus1: "east AC", s_nom: 10 }),
  link("cable", "east AC", "west AC", 30),
  link("pipe", "west H2", "east H2", 5),
  link("electrolysis", "west AC", "west H2"),
  link("far electrolysis", "west AC", "east H2"),
  item("Generator", "wind", { bus: "west AC", carrier: "onwind" }),
];
const NONE = new Map();
const isFolded = () => true;
const group = (label: string, name = "bus_carrier") => ({ group: name, label }) as never;
const draw = (carriers: string[]) => {
  const found = networkOf(network, carriers, NONE, isFolded);
  return { found, all: bundle(arrange(found), found) };
};

test("the network of a carrier has only the branches between two of its buses", () => {
  const { found, all } = draw(["H2"]);
  assert.deepEqual(found.spots.map(({ id }) => id), ["west H2", "east H2"]);
  assert.deepEqual(all.map(({ carrier, elements }) => [carrier, elements.map(({ name }) => name)]), [["H2", ["pipe"]]]);
  // What makes or uses it is at its buses, also if its other end is elsewhere.
  const at = (id: string) => found.at.get(id)!.map(({ name }) => name);
  assert.deepEqual([at("west H2"), at("east H2")], [["electrolysis"], ["far electrolysis"]]);
});

test("branches of a carrier between two places are one lane, whatever their direction", () => {
  const flows = new Map([
    ["line", { loading: 0.5, power: 5 }],
    ["cable", { loading: 0.1, power: 3 }],
  ]);
  const { all } = draw(["AC"]);
  const [lane, ...others] = all;
  assert.equal(others.length, 0);
  // The line is from west to east, and the cable the other way round.
  const isTurned = lane!.path[0]![0] === PLACES.east.x;
  assert.deepEqual(loadsOf(all, flows, NONE).get(lane!), { power: isTurned ? -2 : 2, loading: 0.5 });
  assert.equal(measure(all, NONE, 2, 8).get(lane!)!.capacity, 40);
  // What the optimization chose counts, not what was there before.
  assert.equal(measure(all, new Map([["Link/cable", 90], ["Generator/line", 9999]]), 2, 8).get(lane!)!.capacity, 100);
  // The loading of what was not built says nothing.
  assert.equal(loadsOf(all, flows, new Map([["Line/line", 0]])).get(lane!)!.loading, 0.1);
});

test("lanes of several carriers are side by side, each compared with its own largest one", () => {
  const { all } = draw(["AC", "H2"]);
  const drawings = measure(all, NONE, 2, 8);
  const [ac, h2] = ["AC", "H2"].map((name) => drawings.get(all.find(({ carrier }) => carrier === name)!)!);
  assert.deepEqual([ac!.width, h2!.width, flowWidth(h2!, -2.5), flowWidth(h2!, 0)], [8, 8, 4, 0]);
  assert.ok(Math.abs(ac!.shift - h2!.shift) > 8);
  const crossing = all.find(({ carrier }) => carrier === null)!;
  assert.equal(drawings.get(crossing)!.shift, 0);
});

test("without any capacity, a lane has the usual width", () => {
  const items = network.map((one) => (one.name === "pipe" ? link("pipe", "west H2", "east H2", NaN) : one));
  const found = networkOf(items, ["H2"], NONE, isFolded);
  const all = bundle(arrange(found), found);
  assert.equal(measure(all, NONE, 2, 8).get(all[0]!)!.width, 2);
});

test("a path beside another one keeps its distance, also at a bend", () => {
  const path: [number, number][] = [[0, 0], [10, 0], [10, 10]];
  const [start, bend, end] = beside(path, 0.01);
  assert.ok(Math.abs(start![0]) < 1e-9 && Math.abs(start![1]) > 3);
  assert.ok(Math.abs(end![0] - 10) > 3 && Math.abs(end![1] - 10) < 1e-9);
  assert.ok(bend![0] !== 10 && bend![1] !== 0);
  assert.equal(beside(path, 0), path);
});

test("a selected carrier stands out, and so do those of a component in a network of many", () => {
  const [pipe, wind] = ["pipe", "wind"].map((name) => network.find((one) => one.name === name)!);
  assert.deepEqual(focusOf(network, [pipe!], [group("H2")], null), ["H2"]);
  assert.deepEqual(focusOf(network, [wind!], [], null), ["AC"]);
  assert.deepEqual(focusOf(network, [wind!], [group("onwind", "carrier")], null), ["AC"]);
  assert.deepEqual(focusOf(network, [], [], ["gas"]), ["gas"]);
  assert.equal(focusOf(network, [], [], null), null);
  assert.equal(focusOf(network, buses, [], null), null);
  // A simple network is easy to see as a whole.
  const simple = network.filter(({ name }) => !/gas|heat/.test(name));
  assert.equal(focusOf(simple, [wind!], [], null), null);
  assert.deepEqual(focusOf(simple, [pipe!], [group("H2")], null), ["H2"]);
  // Together with something of another carrier, both stand out.
  assert.deepEqual(focusOf(simple, [pipe!, wind!], [group("H2")], null), ["H2", "AC"]);
  const other = network.find(({ name }) => name === "west AC")!;
  assert.deepEqual(focusOf(simple, [pipe!, other], [group("H2")], null), ["H2", "AC"]);
  // What the user does not draw stays away.
  assert.deepEqual(focusOf(network, [pipe!], [group("H2")], ["AC"]), ["AC"]);
});

test("the legend names only carriers that are moved", () => {
  assert.deepEqual(movedCarriers(network), ["AC", "H2"]);
});

test("the picture of a component says its technology, or else its type", () => {
  const picture = (type: string, carrier: string) => {
    const element = { type, name: "x", items: [item(type, "x", { carrier })] } as never;
    return pictureOf({ type: type as never, elements: [element] });
  };
  assert.deepEqual(
    [picture("Generator", "offwind-ac"), picture("Generator", "Solar"), picture("Generator", "")],
    ["wind", "sun", "bolt"],
  );
  assert.deepEqual([picture("Generator", "gas"), picture("Store", "gas"), picture("Store", "hydrogen"), picture("Store", "")],
    ["flame", "tank", "tank", "battery"]);
  assert.deepEqual([picture("Load", "gas"), picture("Link", "H2 Electrolysis")], ["house", "swap"]);
});

test("a bus shows one picture for each technology, or for each type if there are too many", () => {
  const unit = (name: string, carrier: string) =>
    ({ type: "Generator", name, items: [item("Generator", name, { carrier })] }) as never;
  const some = [unit("a", "gas"), unit("b", "gas"), unit("c", "coal")];
  assert.deepEqual(byTechnology(some, 2).map(({ elements }) => elements.length), [2, 1]);
  assert.deepEqual(byTechnology(some, 1).map(({ elements }) => elements.length), [3]);
});

test("each point of a path knows how far along it is", () => {
  const ways = along([[0, 0], [36, 0], [36, 0], [108, 0]]);
  assert.deepEqual(ways.map(([way]) => Number(way.toFixed(9))), [0, 0.1, 0.1, 0.3]);
  assert.ok(ways.every(([, whole]) => Math.abs(whole - 0.3) < 1e-9));
});

test("arrows are faster on a full line, and none jumps when the loop starts again", () => {
  const speeds = [0, 0.13, 0.5, 0.77, 1].map(speedOf);
  assert.deepEqual(speeds, speeds.toSorted((a, b) => a - b));
  assert.ok(speeds[0]! > 0 && speedOf(3) === speedOf(1));
  for (const speed of speeds) assert.equal((speed * LOOP) % GAP_OF_ARROWS, 0);
});

test("arrows go on from where they are when their speed changes", () => {
  const at = ({ start, speed }: { start: number; speed: number }, second: number) => (start + speed * second) % GAP_OF_ARROWS;
  let pace = paceOf(undefined, 12, 5);
  for (const [speed, second] of [[31.5, 7], [6, 58.3], [20, 3]] as const) {
    const next = paceOf(pace, speed, second);
    const jump = Math.abs(at(next, second) - at(pace, second));
    assert.ok(Math.min(jump, GAP_OF_ARROWS - jump) < 1e-6 && next.start >= 0);
    pace = next;
  }
});
