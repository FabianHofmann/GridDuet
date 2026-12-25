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

export interface Connection {
  id: string;
  item: Item;
  from: string;
  to: string;
}

/** From `bus0` of a branch to each of its other buses: links can have more than two. */
export const connections = (item: Item): Connection[] =>
  Object.entries(item.values)
    .filter(([key, bus]) => isBusAttribute(key) && key !== "bus0" && bus)
    .map(([key, bus]) => ({
      id: `${item.type}/${item.name}/${key}`,
      item,
      from: String(item.values.bus0),
      to: String(bus),
    }));

/** Connections that share both buses, in either direction. On a drawing they overlap. */
export function parallel(all: Connection[]): (connection: Connection) => Connection[] {
  const pair = ({ from, to }: Connection) => [from, to].sort().join("\n");
  const pairs = Map.groupBy(all, pair);
  return (connection) => pairs.get(pair(connection)) ?? [connection];
}

export interface Group {
  type: ComponentType;
  items: Item[];
}

/** What a bus shows: each component, or one group per type if there are too many. */
export function grouped(items: Item[], limit: number): Group[] {
  if (items.length <= limit) return items.map((item) => ({ type: item.type, items: [item] }));
  const byType = Map.groupBy(items, (item) => item.type);
  return [...byType].map(([type, members]) => ({ type, items: members }));
}
