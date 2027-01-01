import assert from "node:assert/strict";
import { test } from "node:test";
import type { EnergyFlows } from "../src/core/generated";
import { layersOf, layoutOf, linesOf } from "../src/features/results/analysis/sankey";

const link = (source: string, target: string, value: number) => ({ source, target, value });
const nodesOf = (links: EnergyFlows["links"]): EnergyFlows["nodes"] =>
  [...new Set(links.flatMap(({ source, target }) => [source, target]))].map((key) => {
    const sum = (end: "source" | "target") => links.reduce((all, one) => (one[end] === key ? all + one.value : all), 0);
    return { key, label: key, color: "", kind: key === "losses" ? "losses" : "technology", value: Math.max(sum("source"), sum("target")), groups: null };
  });

const plain = [link("gas", "plant", 40), link("plant", "AC", 20), link("plant", "losses", 20), link("wind", "AC", 100), link("AC", "demand", 120)];

test("a source stands just before its first use, and losses at the end", () => {
  const { layers, isLoop } = layersOf(nodesOf(plain), plain);
  assert.deepEqual(Object.fromEntries(layers), { gas: 0, plant: 1, wind: 1, AC: 2, losses: 3, demand: 3 });
  assert.ok(!plain.some(isLoop));
});

test("a loop goes back once", () => {
  const links = [link("wind", "AC", 100), link("AC", "electrolysis", 50), link("electrolysis", "H2", 40), link("H2", "turbine", 30), link("turbine", "AC", 15), link("AC", "demand", 65), link("H2", "industry", 10)];
  const { isLoop } = layersOf(nodesOf(links), links);
  assert.deepEqual(links.filter(isLoop).map(({ source, target }) => [source, target]), [["turbine", "AC"]]);
  const { nodes, links: drawn } = layoutOf({ nodes: nodesOf(links), links }, 600, 300);
  assert.equal(drawn.filter((one) => one.isLoop).length, 1);
  assert.ok(nodes.every(({ x, y, height }) => x >= 0 && y >= -0.01 && y + height <= 300.01));
});

test("nodes do not overlap, and links are as wide as their value", () => {
  const { nodes, links } = layoutOf({ nodes: nodesOf(plain), links: plain }, 600, 300);
  for (const layer of new Set(nodes.map((node) => node.layer))) {
    const column = nodes.filter((node) => node.layer === layer).sort((a, b) => a.y - b.y);
    column.slice(1).forEach((node, i) => assert.ok(node.y >= column[i]!.y + column[i]!.height));
  }
  const wind = links.find(({ source }) => source === "wind")!;
  const gas = links.find(({ source }) => source === "gas")!;
  assert.ok(Math.abs(wind.width / gas.width - 2.5) < 1e-6);
});

test("nothing has no places", () => {
  assert.deepEqual(layoutOf({ nodes: [], links: [] }, 600, 300), { nodes: [], links: [] });
});

test("a name takes the lines that it has room for", () => {
  assert.deepEqual(linesOf("From the surroundings", 9, 3), ["From the", "surround…"]);
  assert.deepEqual(linesOf("heat pump", 9, 3), ["heat pump"]);
  assert.deepEqual(linesOf("heat pump", 6, 2), ["heat", "pump"]);
  assert.deepEqual(linesOf("heat pump", 6, 1), ["heat …"]);
});
