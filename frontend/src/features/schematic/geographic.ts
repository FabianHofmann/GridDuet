import type { Item } from "../../core/generated";
import type { Positions } from "./layout";

const GAP = 60;
/** Cells per bus. More of them follow the map better, but need more space. */
const ROOM = 3;

const x = (bus: Item) => Number(bus.values.x ?? 0);
const y = (bus: Item) => Number(bus.values.y ?? 0);

/** Whether the coordinates spread the buses. Several can share a place. */
export const isMapped = (buses: Item[]) =>
  new Set(buses.map((bus) => `${x(bus)} ${y(bus)}`)).size > Math.sqrt(buses.length);

/** Put each bus into the free cell of a grid that is closest to its place on the map. */
export function geographic(
  buses: Item[],
  width: number,
  height: (bus: Item) => number,
): Positions {
  const extent = (values: number[]) => {
    const low = values.reduce((a, b) => Math.min(a, b));
    return { low, size: values.reduce((a, b) => Math.max(a, b)) - low || 1 };
  };
  const [west, south] = [extent(buses.map(x)), extent(buses.map(y))];
  const middle = ((south.low + south.size / 2) * Math.PI) / 180;
  const aspect = (west.size * Math.max(0.2, Math.cos(middle))) / south.size;
  const usual = buses.reduce((sum, bus) => sum + height(bus), 0) / buses.length;
  const shape = Math.min(4, Math.max(0.25, aspect)) * ((usual + GAP) / (width + GAP));
  const columns = Math.ceil(Math.sqrt(buses.length * ROOM * shape));
  const rows = Math.ceil((buses.length * ROOM) / columns);

  const cells = new Map<string, Item>();
  const cellOf = new Map<Item, [number, number]>();
  for (const bus of buses) {
    const cell = closestFree(
      cells,
      ((x(bus) - west.low) / west.size) * (columns - 1),
      (1 - (y(bus) - south.low) / south.size) * (rows - 1),
    );
    cells.set(cell.join(), bus);
    cellOf.set(bus, cell);
  }

  const left = offsets([...cellOf].map(([, [column]]) => [column, width]));
  const top = offsets([...cellOf].map(([bus, [, row]]) => [row, height(bus)]));
  return Object.fromEntries(
    [...cellOf].map(([bus, [column, row]]) => [
      bus.name,
      { x: left.get(column)!, y: top.get(row)! },
    ]),
  );
}

/** Look around the wished place in growing squares. */
function closestFree(cells: Map<string, Item>, x: number, y: number): [number, number] {
  const [column, row] = [Math.round(x), Math.round(y)];
  for (let ring = 0; ; ring++) {
    let best: [number, number] | null = null;
    let closest = Infinity;
    for (let dx = -ring; dx <= ring; dx++) {
      const step = Math.abs(dx) === ring ? 1 : 2 * ring;
      for (let dy = -ring; dy <= ring; dy += step) {
        const distance = Math.hypot(column + dx - x, row + dy - y);
        if (distance >= closest || cells.has(`${column + dx},${row + dy}`)) continue;
        closest = distance;
        best = [column + dx, row + dy];
      }
    }
    if (best) return best;
  }
}

/** Where each used row or column starts. Empty ones take no space. */
function offsets(sizes: [number, number][]): Map<number, number> {
  const largest = new Map<number, number>();
  for (const [at, size] of sizes) largest.set(at, Math.max(size, largest.get(at) ?? 0));
  const starts = new Map<number, number>();
  let next = 0;
  for (const at of [...largest.keys()].sort((a, b) => a - b)) {
    starts.set(at, next);
    next += largest.get(at)! + GAP;
  }
  return starts;
}
