import ELK from "elkjs/lib/elk-api.js";
import ElkWorker from "elkjs/lib/elk-worker.min.js?worker";
import type { Connection } from "../../core/catalogue";
import type { Item } from "../../core/generated";
import { geographic, isMapped } from "./geographic";

export type Positions = Record<string, { x: number; y: number }>;
export const WIDTH = 190;

/** From this many buses on, layers get too wide to read. */
const MANY = 60;

const elk = new ELK({ workerFactory: () => new ElkWorker() });

/** Small networks in layers, large ones like on the map. */
export async function arrange(
  buses: Item[],
  branches: Connection[],
  height: (bus: Item) => number,
): Promise<Positions> {
  if (buses.length > MANY && isMapped(buses)) return geographic(buses, WIDTH, height);
  const known = new Set(buses.map((bus) => bus.name));
  const graph = await elk.layout({
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "DOWN",
      "elk.spacing.nodeNode": "50",
      "elk.layered.spacing.nodeNodeBetweenLayers": "70",
    },
    children: buses.map((bus) => ({ id: bus.name, width: WIDTH, height: height(bus) })),
    edges: branches
      .filter(({ from, to }) => known.has(from) && known.has(to))
      .map(({ id, from, to }) => ({ id, sources: [from], targets: [to] })),
  });
  return Object.fromEntries(
    (graph.children ?? []).map((node) => [node.id, { x: node.x ?? 0, y: node.y ?? 0 }]),
  );
}
