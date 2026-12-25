import assert from "node:assert/strict";
import { test } from "node:test";
import type { CompositePart } from "../src/core/generated.ts";
import { arrange } from "../src/features/composites/diagram.ts";

const link = (name: string, ...buses: string[]): CompositePart => ({
  name,
  type: "Link",
  buses: Object.fromEntries(buses.map((bus, index) => [`bus${index}`, bus])),
});
const places = (parts: CompositePart[]) =>
  Object.fromEntries(arrange(parts).nodes.map(({ id, column, row }) => [id, [column, row]]));

test("a storage goes from its bus to its tank", () => {
  const parts: CompositePart[] = [
    { name: "h2", type: "Bus", buses: {} },
    link("in", "$bus", "@h2"),
    link("out", "@h2", "$bus"),
    { name: "tank", type: "Store", buses: { bus: "@h2" } },
  ];
  assert.deepEqual(places(parts), { $bus: [0, 0], "@in": [1, 0], "@out": [1, 1], "@h2": [2, 0], "@tank": [3, 0] });
  const directed = arrange(parts).edges.filter(({ isDirected }) => isDirected);
  assert.deepEqual(directed.map(({ from, to }) => `${from} ${to}`), ["$bus @in", "@in @h2", "@h2 @out", "@out $bus"]);
});

test("each line ends in the next column", () => {
  const parts = [link("plant", "$gas", "$power", "$heat"), link("boiler", "$gas", "$heat"), link("alone", "a", "b")];
  const { nodes, edges } = arrange(parts);
  const column = new Map(nodes.map((node) => [node.id, node.column]));
  for (const { from, to } of edges) assert.equal(Math.abs(column.get(from)! - column.get(to)!), 1);
  assert.equal(nodes.length, 8);
});

test("parts without a bus are shown, too", () => {
  assert.equal(arrange([{ name: "up", type: "Generator", buses: {} }]).nodes.length, 1);
});
