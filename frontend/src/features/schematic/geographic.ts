/** A card, or a frame with cards inside, and its place on the map. */
export interface Box {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
}
export type Positions = Record<string, { x: number; y: number }>;

const GAP = 60;
/** Cells per box. More of them follow the map better, but need more space. */
const ROOM = 3;

/** Whether the coordinates spread the boxes. Several can share a place. */
export const isMapped = (boxes: Box[]) =>
  new Set(boxes.map(({ x, y }) => `${x} ${y}`)).size > Math.sqrt(boxes.length);

/** Put each box into the free cell of a grid that is closest to its place on the map. */
export function geographic(boxes: Box[]): Positions {
  const extent = (values: number[]) => {
    const low = values.reduce((a, b) => Math.min(a, b));
    return { low, size: values.reduce((a, b) => Math.max(a, b)) - low || 1 };
  };
  const [west, south] = [extent(boxes.map(({ x }) => x)), extent(boxes.map(({ y }) => y))];
  const middle = ((south.low + south.size / 2) * Math.PI) / 180;
  const aspect = (west.size * Math.max(0.2, Math.cos(middle))) / south.size;
  const usual = boxes.reduce((sum, { height }) => sum + height, 0) / boxes.length;
  const width = boxes.reduce((sum, box) => sum + box.width, 0) / boxes.length;
  const shape = Math.min(4, Math.max(0.25, aspect)) * ((usual + GAP) / (width + GAP));
  const columns = Math.ceil(Math.sqrt(boxes.length * ROOM * shape));
  const rows = Math.ceil((boxes.length * ROOM) / columns);

  const cells = new Set<string>();
  const cellOf = new Map<Box, [number, number]>();
  for (const box of boxes) {
    const cell = closestFree(
      cells,
      ((box.x - west.low) / west.size) * (columns - 1),
      (1 - (box.y - south.low) / south.size) * (rows - 1),
    );
    cells.add(cell.join());
    cellOf.set(box, cell);
  }

  const left = offsets([...cellOf].map(([box, [column]]) => [column, box.width]));
  const top = offsets([...cellOf].map(([box, [, row]]) => [row, box.height]));
  return Object.fromEntries(
    [...cellOf].map(([box, [column, row]]) => [
      box.id,
      { x: left.get(column)!, y: top.get(row)! },
    ]),
  );
}

/** Look around the wished place in growing squares. */
function closestFree(cells: Set<string>, x: number, y: number): [number, number] {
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
