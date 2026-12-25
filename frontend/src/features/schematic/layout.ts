import ELK from "elkjs/lib/elk-api.js";
import ElkWorker from "elkjs/lib/elk-worker.min.js?worker";
import type { Connection } from "../../core/catalogue";
import type { Item } from "../../core/generated";
import { geographic, isMapped } from "./geographic";

export type Positions = Record<string, { x: number; y: number }>;
export const WIDTH = 190;

/** From this many buses on, layers get too wide to read. */
const MANY = 60;
/** The same for buses without coordinates. In a grid they look worse, but fit. */
const TOO_MANY = 300;

const elk = new ELK({ workerFactory: () => new ElkWorker() });

/** Give each bus a place in a square, with its neighbours close by. */
function inRows(buses: Item[], branches: Connection[]): Item[] {
  const neighbours = new Map<string, string[]>(buses.map((bus) => [bus.name, []]));
  for (const { from, to } of branches) {
    neighbours.get(from)?.push(to);
    neighbours.get(to)?.push(from);
  }
  const order = new Set<string>();
  for (const { name } of buses) {
    // A set can grow while it is read, so this visits the buses next to the first one,
    // then those next to them.
    const group = new Set(order.has(name) ? [] : [name]);
    for (const next of group)
      for (const other of neighbours.get(next) ?? []) if (neighbours.has(other)) group.add(other);
    for (const member of group) order.add(member);
  }
  const place = new Map([...order].map((name, index) => [name, index]));
  const side = Math.ceil(Math.sqrt(buses.length));
  return buses.map((bus) => {
    const index = place.get(bus.name)!;
    return { ...bus, values: { x: index % side, y: -Math.floor(index / side) } };
  });
}

/** Small networks in layers, large ones like on the map. */
export async function arrange(
  buses: Item[],
  branches: Connection[],
  height: (bus: Item) => number,
): Promise<Positions> {
  if (buses.length > MANY && isMapped(buses)) return geographic(buses, WIDTH, height);
  if (buses.length > TOO_MANY) return geographic(inRows(buses, branches), WIDTH, height);
  const known = new Set(buses.map((bus) => bus.name));
  // One line for each pair, or a storage with its two links would be a cycle, which puts
  // it above everything else.
  const pairs = Map.groupBy(branches, ({ from, to }) => [from, to].sort().join("\n"));
  const graph = await elk.layout({
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "DOWN",
      "elk.spacing.nodeNode": "50",
      "elk.layered.spacing.nodeNodeBetweenLayers": "70",
    },
    children: buses.map((bus) => ({ id: bus.name, width: WIDTH, height: height(bus) })),
    edges: [...pairs.values()]
      .map(([first]) => first!)
      .filter(({ from, to }) => known.has(from) && known.has(to))
      .map(({ id, from, to }) => ({ id, sources: [from], targets: [to] })),
  });
  return Object.fromEntries(
    (graph.children ?? []).map((node) => [node.id, { x: node.x ?? 0, y: node.y ?? 0 }]),
  );
}
