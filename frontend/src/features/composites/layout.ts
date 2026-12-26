import type { CompositePart } from "../../core/generated";

export interface Node {
  id: string;
  /** What it stands for, or null for a bus of the network. */
  part: CompositePart | null;
  label: string;
  column: number;
  row: number;
}

export interface Edge {
  from: string;
  to: string;
  /** False for what only belongs to a bus, such as a store. */
  isDirected: boolean;
}

/**
 * Place the parts of a composite in columns, from the first bus of the network on.
 *
 * Buses and the other parts take turns, so each line ends in the next column.
 */
export function arrange(parts: CompositePart[]): { nodes: Node[]; edges: Edge[] } {
  const known = new Map<string, Omit<Node, "column" | "row">>();
  const edges: Edge[] = [];
  const inner = new Set(parts.filter(({ type }) => type === "Bus").map(({ name }) => `@${name}`));
  for (const part of parts) {
    if (part.type === "Bus") continue;
    for (const [end, bus] of Object.entries(part.buses)) {
      if (!inner.has(bus)) known.set(bus, { id: bus, part: null, label: bus.replace(/^\$/, "") });
      const id = `@${part.name}`;
      const isDirected = end !== "bus";
      edges.push(end === "bus0" || end === "bus" ? { from: bus, to: id, isDirected } : { from: id, to: bus, isDirected });
    }
  }
  // The buses of the network come first, because the search starts there.
  for (const part of parts) known.set(`@${part.name}`, { id: `@${part.name}`, part, label: part.name });

  const next = new Map<string, string[]>([...known.keys()].map((id) => [id, []]));
  for (const { from, to } of edges) {
    next.get(from)!.push(to);
    next.get(to)!.push(from);
  }
  const columns = new Map<string, number>();
  for (const start of known.keys()) {
    if (columns.has(start)) continue;
    columns.set(start, 0);
    // A list can grow while it is read.
    const reached = [start];
    for (const id of reached)
      for (const other of next.get(id)!)
        if (!columns.has(other)) {
          columns.set(other, columns.get(id)! + 1);
          reached.push(other);
        }
  }
  const filled = new Map<number, number>();
  const nodes = [...columns].map(([id, column]) => {
    const row = filled.get(column) ?? 0;
    filled.set(column, row + 1);
    return { ...known.get(id)!, column, row };
  });
  return { nodes, edges };
}
