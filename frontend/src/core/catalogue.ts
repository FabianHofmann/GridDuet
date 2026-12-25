import { CATALOGUE, type ComponentType, type Item } from "./generated";

export { CATALOGUE };
export const TYPES = Object.keys(CATALOGUE) as ComponentType[];
/** Types that say something about others. PyPSA counts buses among them too, but they are
 * real things that one picks, so here they are components that a group can contain. */
export const GROUP_TYPES: ComponentType[] = ["Carrier", "GlobalConstraint"];
export const COMPONENT_TYPES = TYPES.filter((type) => !GROUP_TYPES.includes(type));

export const refKey = ({ type, name }: { type: string; name: string }) => `${type}/${name}`;

const attributes = (type: ComponentType): readonly string[] => CATALOGUE[type].main_attributes;

/** Connects buses, like a line. */
export const isBranch = (type: ComponentType) => attributes(type).includes("bus0");
/** Belongs to one bus, like a generator. */
export const isAttached = (type: ComponentType) => attributes(type).includes("bus");
export const isBusAttribute = (attribute: string) => /^bus\d*$/.test(attribute);

/** What a drawing shows as one thing: a component, or a composite with all of its parts. */
export interface Element {
  type: ComponentType | "Composite";
  name: string;
  /** The component itself, or the parts of the composite. */
  items: Item[];
  /** The type of the composite. */
  kind?: string;
}

export const asElement = (item: Item): Element => ({ type: item.type, name: item.name, items: [item] });

export interface Connection {
  id: string;
  element: Element;
  /** Buses, or in a drawing the places of `Sketch`. */
  from: string;
  to: string;
}

/** From `bus0` of a branch to each of its other buses: links can have more than two. */
export function connections(item: Item): Connection[] {
  const element = asElement(item);
  return Object.entries(item.values)
    .filter(([key, bus]) => isBusAttribute(key) && key !== "bus0" && bus)
    .map(([key, bus]) => ({
      id: `${item.type}/${item.name}/${key}`,
      element,
      from: String(item.values.bus0),
      to: String(bus),
    }));
}

/** The names of the buses that a component is connected to. A bus is not connected to itself. */
export const busesAt = (item: Item): string[] =>
  Object.entries(item.values).flatMap(([key, bus]) => (isBusAttribute(key) && bus ? String(bus) : []));

/** Connections that share both buses, in either direction. On a drawing they overlap. */
export function parallel(all: Connection[]): (connection: Connection) => Connection[] {
  const pair = ({ from, to }: Connection) => [from, to].sort().join("\n");
  const pairs = Map.groupBy(all, pair);
  return (connection) => pairs.get(pair(connection)) ?? [connection];
}

export interface Group {
  type: Element["type"];
  elements: Element[];
  items: Item[];
  /** What to call them. */
  text: string;
}

/** What a bus shows: each element, or one group per type if there are too many. */
export function grouped(elements: Element[], limit: number): Group[] {
  const one = (element: Element): Group => ({ ...element, elements: [element], text: element.name });
  if (elements.length <= limit) return elements.map(one);
  const byType = Map.groupBy(elements, ({ type, kind }) => (kind ? `${type}/${kind}` : type));
  return [...byType.values()].map((members) => {
    const [{ type, kind }, ...others] = members as [Element, ...Element[]];
    if (others.length === 0) return one(members[0]!);
    const kinds = type === "Composite" ? kind : CATALOGUE[type].plural.replaceAll("_", " ");
    return {
      type,
      elements: members,
      items: members.flatMap(({ items }) => items),
      text: `${members.length} ${kinds}`,
    };
  });
}

/** How to mark the type of a component or of a composite. */
export const markOf = (type: Element["type"]) => (type === "Composite" ? COMPOSITE : CATALOGUE[type]);
const COMPOSITE = { symbol: "▣", color: "#c2491d" };
