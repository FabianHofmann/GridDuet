import ELK from "elkjs/lib/elk-api.js";
import ElkWorker from "elkjs/lib/elk-worker.min.js?worker";
import type { Connection } from "../../core/catalogue";
import type { Sketch, Spot } from "../../core/sketch";
import { geographic, isMapped, type Box, type Positions } from "./geographic";

export type { Positions };
export const WIDTH = 190;

/** From this many buses on, layers get too wide to read. */
const MANY = 60;
/** The same for buses without coordinates. In a grid they look worse, but fit. */
const TOO_MANY = 300;

const elk = new ELK({ workerFactory: () => new ElkWorker() });

/** Around the cards in a frame, whose title is above them. */
const INSET = { top: 58, side: 18 };

type Line = Pick<Connection, "id" | "from" | "to">;

/** Give each box a place in a square, with its neighbours close by. */
function inRows(boxes: Box[], lines: Line[]): Box[] {
  const neighbours = new Map<string, string[]>(boxes.map(({ id }) => [id, []]));
  for (const { from, to } of lines) {
    neighbours.get(from)?.push(to);
    neighbours.get(to)?.push(from);
  }
  const order = new Set<string>();
  for (const { id } of boxes) {
    // A set can grow while it is read, so this visits the boxes next to the first one,
    // then those next to them.
    const group = new Set(order.has(id) ? [] : [id]);
    for (const next of group)
      for (const other of neighbours.get(next) ?? []) if (neighbours.has(other)) group.add(other);
    for (const member of group) order.add(member);
  }
  const place = new Map([...order].map((id, index) => [id, index]));
  const side = Math.ceil(Math.sqrt(boxes.length));
  return boxes.map((box) => {
    const index = place.get(box.id)!;
    return { ...box, x: index % side, y: -Math.floor(index / side) };
  });
}

/** Small networks in layers, large ones like on the map. */
async function place(boxes: Box[], lines: Line[]): Promise<Positions> {
  if (boxes.length > MANY && isMapped(boxes)) return geographic(boxes);
  if (boxes.length > TOO_MANY) return geographic(inRows(boxes, lines));
  if (boxes.length === 1) return { [boxes[0]!.id]: { x: 0, y: 0 } };
  const known = new Set(boxes.map(({ id }) => id));
  // One line for each pair, or a storage with its two links would be a cycle, which puts
  // it above everything else.
  const pairs = Map.groupBy(lines, ({ from, to }) => [from, to].sort().join("\n"));
  const graph = await elk.layout({
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "DOWN",
      "elk.spacing.nodeNode": "50",
      "elk.layered.spacing.nodeNodeBetweenLayers": "70",
    },
    children: boxes.map(({ id, width, height }) => ({ id, width, height })),
    edges: [...pairs.values()]
      .map(([first]) => first!)
      .filter(({ from, to }) => known.has(from) && known.has(to))
      .map(({ id, from, to }) => ({ id, sources: [from], targets: [to] })),
  });
  return Object.fromEntries(
    (graph.children ?? []).map((node) => [node.id, { x: node.x ?? 0, y: node.y ?? 0 }]),
  );
}

const mean = (values: number[]) =>
  values.length ? values.reduce((a, b) => a + b, 0) / values.length : 0;

export interface Arranged {
  positions: Positions;
  /** How large the frames are. */
  sizes: Record<string, { width: number; height: number }>;
}

/**
 * Find a place for all buses and composites. An open composite is one box, which is as
 * large as what is inside. So the rest of the drawing makes room, and stays as it is.
 */
export async function arrange(drawing: Sketch, height: (id: string) => number): Promise<Arranged> {
  const { spots, links, frames } = drawing;
  const frameOf = new Map(frames.flatMap(({ id, inside }) => inside.map((bus) => [bus, id])));
  const byId = new Map(spots.map((spot) => [spot.id, spot]));
  const coordinates = (ids: string[]) => {
    const buses = ids.flatMap((id) => byId.get(id) ?? []).filter(({ element }) => element.type === "Bus");
    const at = (key: "x" | "y") =>
      mean(buses.map(({ element }) => Number(element.items[0]!.values[key] ?? 0)));
    return { x: at("x"), y: at("y") };
  };
  const boxOf = ({ id, element, around }: Spot): Box => ({
    id,
    ...coordinates(element.type === "Bus" ? [id] : around),
    width: WIDTH,
    height: height(id),
  });

  const sizes: Arranged["sizes"] = {};
  const within = await Promise.all(
    frames.map(async ({ id, inside }) => {
      const boxes = inside.flatMap((bus) => byId.get(bus) ?? []).map(boxOf);
      const own = links.filter(({ from, to }) => frameOf.get(from) === id && frameOf.get(to) === id);
      const positions = await place(boxes, own);
      const edge = (side: "x" | "y", size: "width" | "height") =>
        boxes.reduce((most, box) => Math.max(most, positions[box.id]![side] + box[size]), 0);
      sizes[id] = {
        width: edge("x", "width") + 2 * INSET.side,
        height: edge("y", "height") + INSET.top + INSET.side,
      };
      return { id, positions };
    }),
  );

  const top = (id: string) => frameOf.get(id) ?? id;
  const boxes = [
    ...spots.filter(({ id }) => !frameOf.has(id)).map(boxOf),
    ...frames.map(({ id, inside }) => ({ id, ...coordinates(inside), ...sizes[id]! })),
  ];
  const lines = links
    .map(({ id, from, to }) => ({ id, from: top(from), to: top(to) }))
    .filter(({ from, to }) => from !== to);
  const positions = await place(boxes, lines);
  for (const { id, positions: inner } of within)
    for (const [bus, { x, y }] of Object.entries(inner))
      positions[bus] = { x: positions[id]!.x + INSET.side + x, y: positions[id]!.y + INSET.top + y };
  return { positions, sizes };
}
