/** Decides what fits on the map at a zoom level. All sizes are in pixels. */

export interface Place {
  name: string;
  /** Position in the world, from 0 to 1. */
  x: number;
  y: number;
  /** Buses at the same place get rank 0, 1, 2 and so on. */
  rank: number;
  labelWidth: number;
  badgesWidth: number;
}

export interface Visible {
  /** How far each visible label is below its bus. */
  labels: Map<string, number>;
  badges: Set<string>;
  /** Buses whose badges do not fit, and where a small mark says so. Null if not even that fits. */
  hidden: Map<string, [right: number, down: number] | null>;
}

const LINE_HEIGHT = 20;
const BADGE_HEIGHT = 26;
const CELL = 64;
const MARK = { width: 24, height: 16 };
/** With more of them, the marks would hide the network. A line of text says it then. */
const MOST_MARKS = 60;

type Box = [left: number, top: number, right: number, bottom: number];

const RADIUS = { least: 2.5, most: 8 };
const REACH = 14;

/** Size of the world at a zoom level of the map. */
export const worldSize = (zoom: number) => 512 * 2 ** zoom;

/** Mercator projection. */
export function project(longitude: number, latitude: number): { x: number; y: number } {
  const limited = Math.min(85, Math.max(-85, latitude));
  const angle = Math.PI / 4 + (limited * Math.PI) / 360;
  return {
    x: (longitude + 180) / 360,
    y: (1 - Math.log(Math.tan(angle)) / Math.PI) / 2,
  };
}

export const unproject = (x: number, y: number): [number, number] => [
  x * 360 - 180,
  (Math.atan(Math.exp(Math.PI * (1 - 2 * y))) * 360) / Math.PI - 90,
];

/** The usual distance from a bus to the next one, measured for some of them. */
export function usualDistance(places: Place[]): number {
  const step = Math.ceil(places.length / 200);
  const distances = places
    .filter((_, index) => index % step === 0)
    .map((from) =>
      places.reduce((closest, to) => {
        const distance = Math.hypot(to.x - from.x, to.y - from.y);
        return distance > 0 ? Math.min(closest, distance) : closest;
      }, Infinity),
    )
    .sort((a, b) => a - b);
  return distances[Math.floor(distances.length / 2)] ?? Infinity;
}

/** Buses are smaller where they are close together. */
export const dotRadius = (distance: number, zoom: number) =>
  Math.min(RADIUS.most, Math.max(RADIUS.least, distance * worldSize(zoom) * 0.2));

/** How far around a bus a click still means it: more than a small dot, but not where the next bus is. */
export const clickRadius = (radius: number, distance: number, zoom: number) =>
  Math.max(radius, Math.min(REACH, (distance * worldSize(zoom)) / 2));

/** Radius of a bus, with a ring for each other bus at the same place. */
export const ringRadius = (radius: number, rank: number) => radius + rank * (2 + radius / 4);

/** How a bus is drawn if `inside` selected ones are at the same place, within its own ring. Its ring
    then moves outwards, so that it stays visible. Not for each of them, as there can be dozens. */
export function outline(radius: number, rank: number, isSelected: boolean, inside: number) {
  const width = Math.max(2, Math.min(4, radius / 2));
  const middle = ringRadius(radius, rank) + Math.min(2, inside) * (3 + width) + (isSelected ? 3 : 0);
  return {
    radius: middle,
    width: isSelected ? width : Math.min(2, radius / 3),
    /** Only for a selected bus. */
    halo: middle + width / 2 + Math.max(3, radius),
  };
}

/** Where labels can go, relative to the bus: above, or else below. */
const labelOffsets = (radius: number, rank: number, badgesWidth: number) => {
  // Clear of the badges, which are higher than a small bus.
  const least = badgesWidth > 0 ? (BADGE_HEIGHT + LINE_HEIGHT) / 2 - 1 : 0;
  const distance = Math.max(radius + 12, least) + rank * (badgesWidth > 0 ? BADGE_HEIGHT : LINE_HEIGHT);
  return [-distance, distance];
};
/** Where the badges start. */
export const badgeOffset = (radius: number, rank: number): [number, number] => [
  radius + 5,
  rank * BADGE_HEIGHT,
];

/** What the label and the badges of a bus cover, relative to it: the middle and the size. */
export interface Covered {
  offset: [number, number];
  size: [number, number];
}

/** Where a name of the background would be hard to read, or say the name of a bus again. */
export function covered(place: Place, visible: Visible, radius: number): Covered[] {
  const { name, rank, labelWidth, badgesWidth } = place;
  const boxes: Covered[] = [];
  const label = visible.labels.get(name);
  if (label !== undefined) {
    // Also above the bus, where the background writes the name of a city.
    const top = Math.min(label - LINE_HEIGHT / 2, -radius - LINE_HEIGHT);
    const bottom = Math.max(label + LINE_HEIGHT / 2, radius);
    boxes.push({ offset: [0, (top + bottom) / 2], size: [labelWidth, bottom - top] });
  }
  if (visible.badges.has(name)) {
    const [right, down] = badgeOffset(radius, rank);
    boxes.push({ offset: [right + badgesWidth / 2, down], size: [badgesWidth, BADGE_HEIGHT] });
  }
  return boxes;
}

/** Where the mark for hidden badges can go: beside the bus, or at one of its corners. */
const markOffsets = (radius: number): [number, number][] => {
  const [right, down] = [radius + MARK.width / 2 + 2, radius + MARK.height / 2 + 2];
  return [[right, 0], [-right, 0], [right, down], [-right, down], [right, -down], [-right, -down], [0, down], [0, -down]];
};

/**
 * Show the label and the badges of a bus only where they cover nothing else.
 * The first places win.
 */
export function declutter(places: Place[], zoom: number, radius: number): Visible {
  const scale = worldSize(zoom);
  const taken = new Map<string, Box[]>();
  const cells = ([left, top, right, bottom]: Box) => {
    const keys: string[] = [];
    for (let x = Math.floor(left / CELL); x <= Math.floor(right / CELL); x++)
      for (let y = Math.floor(top / CELL); y <= Math.floor(bottom / CELL); y++)
        keys.push(`${x},${y}`);
    return keys;
  };
  const take = (box: Box) => {
    for (const key of cells(box)) {
      const boxes = taken.get(key);
      if (boxes) boxes.push(box);
      else taken.set(key, [box]);
    }
  };
  const isFree = (box: Box) =>
    cells(box).every((key) =>
      (taken.get(key) ?? []).every(
        (other) =>
          box[2] <= other[0] || other[2] <= box[0] || box[3] <= other[1] || other[3] <= box[1],
      ),
    );

  for (const place of places) {
    const [x, y] = [place.x * scale, place.y * scale];
    take([x - radius, y - radius, x + radius, y + radius]);
  }

  const visible: Visible = { labels: new Map(), badges: new Set(), hidden: new Map() };
  const half = LINE_HEIGHT / 2 - 1;
  const isPlaced = (box: Box) => {
    const free = isFree(box);
    if (free) take(box);
    return free;
  };
  for (const { name, x, y, rank, labelWidth, badgesWidth } of places) {
    const [left, top] = [x * scale, y * scale];
    const offset = labelOffsets(radius, rank, badgesWidth).find((below) =>
      isPlaced([
        left - labelWidth / 2,
        top + below - half,
        left + labelWidth / 2,
        top + below + half,
      ]),
    );
    if (offset !== undefined) visible.labels.set(name, offset);
    const [right, down] = badgeOffset(radius, rank);
    const badges: Box = [
      left + right,
      top + down - BADGE_HEIGHT / 2,
      left + right + badgesWidth,
      top + down + BADGE_HEIGHT / 2,
    ];
    if (badgesWidth > 0) {
      if (isPlaced(badges)) visible.badges.add(name);
      else visible.hidden.set(name, null);
    }
  }
  // Last, so that the marks take no space from what they stand for.
  if (visible.hidden.size > MOST_MARKS) return visible;
  for (const { name, x, y } of places.filter(({ name }) => visible.hidden.has(name))) {
    const [left, top] = [x * scale, y * scale];
    const free = markOffsets(radius).find(([right, down]) =>
      isPlaced([
        left + right - MARK.width / 2,
        top + down - MARK.height / 2,
        left + right + MARK.width / 2,
        top + down + MARK.height / 2,
      ]),
    );
    visible.hidden.set(name, free ?? null);
  }
  return visible;
}
