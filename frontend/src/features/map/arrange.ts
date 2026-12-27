import { grouped, markOf, parallel, type Connection, type Element, type Group } from "../../core/catalogue";
import type { Item } from "../../core/generated";
import { coordinatesOf, isLocated, locate, type Point } from "../../core/places";
import { compositeId, type Sketch } from "../../core/sketch";
import { project, usualDistance, type Place } from "./declutter";
import { connect, routeOf, type Routes } from "./routes";

const MOST_BADGES = 4;
const MOST_RINGS = 3;

/**
 * One bus, or all buses of a place if there are too many to draw. A composite between two
 * places has a dot like a bus, too, half way between them.
 */
export interface Bus extends Place {
  type: Element["type"];
  elements: Element[];
  items: Item[];
  label: string;
  position: Point;
}
export interface Badge extends Group {
  bus: Bus;
  shift: number;
  text: string;
}
export interface Branch extends Connection {
  /** This one, and others that it covers. */
  elements: Element[];
  items: Item[];
  /** Straight, or along the route that a shape has for it. */
  path: Point[];
}
/** A bus with what is attached to it. */
export interface Site {
  element: Element;
  attached: Element[];
}
export interface Drawn {
  buses: Bus[];
  /** The drawn bus of each bus. */
  byName: Map<string, Bus>;
  badges: Badge[];
  branches: Branch[];
  /** Everything at each place, by its position. No bus is left out, and nothing is grouped. */
  sites: Map<string, Site[]>;
  distance: number;
  unplaced: number;
}

const badgeText = ({ type, elements }: Group) =>
  elements.length > 1 ? `${markOf(type).symbol} ${elements.length}` : markOf(type).symbol;
export const badgeWidth = (text: string) => 14 + text.length * 8;

const pointOf = (bus: Item) => (isLocated(bus) ? coordinatesOf(bus) : undefined);

/** What the map draws, and where. */
export function arrange(drawing: Sketch, routes: Routes = new Map()): Drawn {
  const { spots, at, links } = drawing;
  const { points, beside } = locate(spots, pointOf);
  const byName = new Map<string, Bus>();
  const buses: Bus[] = [];
  const add = (members: Sketch["spots"], rank: number, position: Point) => {
    const [first] = members as [Sketch["spots"][number]];
    const { name, type } = first.element;
    const label = members.length > 1 ? `${name} +${members.length - 1}` : name;
    const bus: Bus = {
      name: first.id,
      type,
      label,
      ...project(...position),
      rank,
      labelWidth: 8 + label.length * 7,
      badgesWidth: 0,
      elements: members.map(({ element }) => element),
      items: members.flatMap(({ element }) => element.items),
      position,
    };
    buses.push(bus);
    for (const { id } of members) byName.set(id, bus);
  };
  const placed = spots.filter(({ id }) => points.has(id) && !beside.has(id));
  for (const members of Map.groupBy(placed, ({ id }) => points.get(id)!.join()).values()) {
    const position = points.get(members[0]!.id)!;
    if (members.length > MOST_RINGS) add(members, 0, position);
    else members.forEach((spot, rank) => add([spot], rank, position));
  }

  const siteOf = new Map<string, Site>(placed.map(({ id, element }) => [id, { element, attached: [] }]));
  const sites = Map.groupBy(siteOf.values(), ({ element }) =>
    byName.get(element.type === "Composite" ? compositeId(element.name) : element.name)!.position.join(),
  );
  const atBus = new Map<Bus, Set<Element>>(buses.map((bus) => [bus, new Set()]));
  const attach = (id: string, element: Element) => {
    const [bus, site] = [byName.get(id), siteOf.get(id)];
    if (!bus || !site) return;
    atBus.get(bus)!.add(element);
    if (!site.attached.includes(element)) site.attached.push(element);
  };
  for (const [id, host] of beside) {
    byName.set(id, byName.get(host)!);
    siteOf.set(id, siteOf.get(host)!);
  }
  for (const [id, elements] of at) for (const element of elements) attach(id, element);
  for (const { id, element } of spots) if (beside.has(id)) attach(id, element);
  // A branch between two buses at the same place, like a transformer, has no length.
  const branches: Connection[] = [];
  const degree = new Map<string, number>();
  for (const branch of links) {
    const [from, to] = [byName.get(branch.from), byName.get(branch.to)];
    // A composite at a bus has a badge there, and no lines of its own.
    const isBeside =
      branch.element.type === "Composite" && beside.has(compositeId(branch.element.name));
    if (!from || !to || isBeside) continue;
    for (const { name } of [from, to]) degree.set(name, (degree.get(name) ?? 0) + 1);
    if (from.position.join() !== to.position.join()) branches.push(branch);
    else attach(branch.from, branch.element);
  }

  const badges: Badge[] = [];
  for (const [bus, attached] of atBus)
    for (const group of grouped([...attached], MOST_BADGES)) {
      const text = badgeText(group);
      badges.push({ ...group, bus, text, shift: bus.badgesWidth });
      bus.badgesWidth += badgeWidth(text);
    }
  const siblings = parallel(branches);
  const paths = new Map<Connection, Point[]>();
  const routed = new Set<Element>();
  for (const branch of branches) {
    const ends = [byName.get(branch.from)!.position, byName.get(branch.to)!.position] as const;
    // A link can have more than two buses. Its route goes to the first of them.
    const route = routed.has(branch.element) ? undefined : routeOf(routes, branch.element);
    if (route) routed.add(branch.element);
    paths.set(branch, route ? connect(ends[0], route, ends[1]) : [...ends]);
  }
  /** Those that a branch covers: they are between the same buses, and take the same way. */
  const covered = (branch: Connection) => {
    const all = siblings(branch);
    if (!all.some(({ element }) => routed.has(element))) return all;
    const wayOf = (one: Connection) => paths.get(one)!.map(String).sort().join(" ");
    const way = wayOf(branch);
    return all.filter((one) => one === branch || wayOf(one) === way);
  };
  const importance = (bus: Bus) => degree.get(bus.name) ?? 0;
  buses.sort((a, b) => importance(b) - importance(a));
  return {
    buses,
    byName,
    badges,
    branches: branches.map((b) => {
      const elements = covered(b).map(({ element }) => element);
      return { ...b, path: paths.get(b)!, elements, items: elements.flatMap(({ items }) => items) };
    }),
    sites,
    distance: usualDistance(buses),
    unplaced: spots.length - points.size,
  };
}
