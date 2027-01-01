import type { EnergyFlows } from "../../../core/generated";

type Node = EnergyFlows["nodes"][number];
type Link = EnergyFlows["links"][number];
export interface PlacedNode extends Node {
  x: number;
  y: number;
  height: number;
  layer: number;
}
export interface PlacedLink extends Link {
  width: number;
  /** The outline of the flow. */
  path: string;
  /** It goes back to where the energy came from, below the others. */
  isLoop: boolean;
}

export const NODE_WIDTH = 12;
/** Between two nodes of a column, so that each has room for its name. */
const PADDING = 18;
const LOOP_GAP = 8;
/** How far the inner edge of a loop reaches beyond its nodes. */
const TURN = 10;
const ROUNDS = 24;

/** An order in which most energy flows forward. Without a loop, all of it does. */
export function orderOf(keys: string[], links: Link[]): Map<string, number> {
  const left = new Set(keys);
  const first: string[] = [];
  const last: string[] = [];
  const sum = (key: string, from: "source" | "target", to: "source" | "target") =>
    links.reduce((all, link) => (link[from] === key && left.has(link[to]) && link[to] !== key ? all + link.value : all), 0);
  const take = (key: string, list: string[]) => {
    left.delete(key);
    list.push(key);
  };
  while (left.size > 0) {
    const flows = [...left].map((key) => ({ key, out: sum(key, "source", "target"), into: sum(key, "target", "source") }));
    const sources = flows.filter(({ into }) => into === 0);
    const sinks = flows.filter(({ out, into }) => out === 0 && into > 0);
    if (sources.length + sinks.length > 0) {
      for (const { key } of sources) take(key, first);
      for (const { key } of sinks) take(key, last);
    } else {
      // In a loop, the one that gives most more than it takes comes first.
      take(flows.reduce((best, one) => (one.out - one.into > best.out - best.into ? one : best)).key, first);
    }
  }
  return new Map([...first, ...last.reverse()].map((key, i) => [key, i]));
}

/** The column of each node: after all that flows into it, and a source just before its first use. */
export function layersOf(nodes: Pick<Node, "key" | "kind">[], links: Link[]): { layers: Map<string, number>; isLoop: (link: Link) => boolean } {
  const order = orderOf(nodes.map(({ key }) => key), links);
  const isLoop = ({ source, target }: Link) => order.get(source)! >= order.get(target)!;
  const forward = links.filter((link) => !isLoop(link));
  const layers = new Map<string, number>();
  for (const key of [...order.keys()]) {
    const before = forward.filter(({ target }) => target === key).map(({ source }) => layers.get(source)!);
    layers.set(key, before.length > 0 ? Math.max(...before) + 1 : 0);
  }
  for (const key of order.keys()) {
    const next = forward.filter(({ source }) => source === key).map(({ target }) => layers.get(target)!);
    if (!forward.some(({ target }) => target === key) && next.length > 0) layers.set(key, Math.min(...next) - 1);
  }
  const end = Math.max(0, ...layers.values());
  for (const { key, kind } of nodes) if (kind === "losses") layers.set(key, end);
  return { layers, isLoop };
}

/** Where to draw the nodes and the links, in a box of this size. */
export function layoutOf({ nodes, links }: Pick<EnergyFlows, "nodes" | "links">, width: number, height: number): { nodes: PlacedNode[]; links: PlacedLink[] } {
  if (nodes.length === 0) return { nodes: [], links: [] };
  const { layers, isLoop } = layersOf(nodes, links);
  const columns: PlacedNode[][] = [];
  for (const node of nodes) {
    const layer = layers.get(node.key)!;
    (columns[layer] ??= []).push({ ...node, layer, x: 0, y: 0, height: 0 });
  }
  const loops = links.filter(isLoop);
  const inLoops = loops.reduce((sum, { value }) => sum + value, 0);
  const most = Math.max(...columns.map((column) => column.length));
  const padding = Math.min(PADDING, (0.6 * height) / most);
  const room = height - LOOP_GAP * loops.length;
  const scale = Math.max(
    0,
    Math.min(...columns.map((column) => (room - padding * (column.length - 1) - column.length) / (column.reduce((sum, { value }) => sum + value, 0) + inLoops))),
  );
  const bottom = room - inLoops * scale;
  // A loop around the first or the last columns needs room beside them.
  const last = columns.length - 1;
  let [before, after, step] = [0, 0, 0];
  for (let round = 0; round < 3; round += 1) {
    step = last > 0 ? Math.max(NODE_WIDTH, (width - NODE_WIDTH - before - after) / last) : 0;
    const reach = (value: number, columnsBeside: number) => Math.max(0, TURN + value * scale - columnsBeside * step);
    before = Math.max(0, ...loops.map(({ target, value }) => reach(value, layers.get(target)!)));
    after = Math.max(0, ...loops.map(({ source, value }) => reach(value, last - layers.get(source)!)));
  }
  const placed = new Map<string, PlacedNode>();
  columns.forEach((column, layer) => {
    for (const node of column) {
      node.x = before + layer * step;
      node.height = Math.max(1, node.value * scale);
      placed.set(node.key, node);
    }
    spread(column, padding, bottom);
  });
  const forward = links.filter((link) => !isLoop(link));
  const middle = ({ y, height }: PlacedNode) => y + height / 2;
  for (let round = 0; round < ROUNDS; round += 1) {
    const isForward = round % 2 === 0;
    for (const column of isForward ? columns : [...columns].reverse()) {
      for (const node of column) {
        const near = forward.flatMap(({ source, target, value }) => (isForward ? target === node.key : source === node.key) ? [{ value, at: middle(placed.get(isForward ? source : target)!) }] : []);
        const sum = near.reduce((all, { value }) => all + value, 0);
        if (sum > 0) node.y = near.reduce((all, { value, at }) => all + value * at, 0) / sum - node.height / 2;
      }
      column.sort((a, b) => middle(a) - middle(b));
      spread(column, padding, bottom);
    }
  }

  // The ends of the links lie on each other at their node, in the order of where they go. Loops are at the bottom.
  const ends = new Map<Link, { from: number; to: number }>(links.map((link) => [link, { from: 0, to: 0 }]));
  for (const node of placed.values()) {
    for (const [own, other, end] of [["source", "target", "from"], ["target", "source", "to"]] as const) {
      const rank = (link: Link) => (isLoop(link) ? 1e9 : 0) + middle(placed.get(link[other])!);
      let at = node.y;
      for (const link of links.filter((one) => one[own] === node.key).sort((a, b) => rank(a) - rank(b))) {
        ends.get(link)![end] = at + (link.value * scale) / 2;
        at += link.value * scale;
      }
    }
  }
  let below = bottom;
  const drawn = links.map((link): PlacedLink => {
    const { from, to } = ends.get(link)!;
    const size = link.value * scale;
    const [start, end] = [placed.get(link.source)!.x + NODE_WIDTH, placed.get(link.target)!.x];
    const common = { ...link, width: size };
    if (!isLoop(link)) {
      // Thin ones can still be seen.
      const [mid, half] = [(start + end) / 2, Math.max(0.5, size / 2)];
      const edge = (x0: number, y0: number, x1: number, y1: number) => `${num(x0)} ${num(y0)}C${num(mid)} ${num(y0)} ${num(mid)} ${num(y1)} ${num(x1)} ${num(y1)}`;
      return { ...common, isLoop: false, path: `M${edge(start, from - half, end, to - half)}L${edge(end, to + half, start, from + half)}Z` };
    }
    const top = below + LOOP_GAP;
    const half = size / 2;
    below = top + size;
    /** Around one end: the outer edge, or the inner one. */
    const turn = (x: number, y: number, out: number, isDown: boolean, at: number) => {
      const reach = x + out;
      const [first, last] = isDown ? [y, at] : [at, y];
      return `${num(x)} ${num(first)}C${num(reach)} ${num(first)} ${num(reach)} ${num(last)} ${num(x)} ${num(last)}`;
    };
    // A curve goes three quarters of the way to its control points.
    const [outer, inner] = [((TURN + size) * 4) / 3, (TURN * 4) / 3];
    return {
      ...common,
      isLoop: true,
      path: `M${turn(start, from - half, outer, true, below)}L${turn(end, to - half, -outer, false, below)}L${turn(end, to + half, -inner, true, top)}L${turn(start, from + half, inner, false, top)}Z`,
    };
  });
  return { nodes: columns.flat(), links: drawn };
}

const num = (value: number) => value.toFixed(1);

/** Move the nodes of a column apart, in their order, and into the box. */
function spread(column: PlacedNode[], padding: number, bottom: number) {
  let free = 0;
  for (const node of column) {
    node.y = Math.max(node.y, free);
    free = node.y + node.height + padding;
  }
  let end = bottom;
  for (const node of [...column].reverse()) {
    node.y = Math.min(node.y, end - node.height);
    end = node.y - padding;
  }
}

/** A name in as many lines as there is room for, with a line for each few words. */
export function linesOf(name: string, width: number, most: number): string[] {
  const lines: string[] = [];
  for (const word of name.split(" ")) {
    const last = lines.at(-1);
    if (last !== undefined && (lines.length >= most || last.length + 1 + word.length <= width)) lines[lines.length - 1] = `${last} ${word}`;
    else lines.push(word);
  }
  return lines.map((line) => (line.length > width ? `${line.slice(0, Math.max(3, width - 1))}…` : line));
}
