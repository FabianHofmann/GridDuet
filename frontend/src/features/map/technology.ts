import { grouped, type Element, type Group } from "../../core/catalogue";
import { find } from "../../core/technology";

/** The pictures that a component can have on the map. */
export type Picture = NonNullable<ReturnType<typeof find<"picture">>> | "tank" | "bolt" | "house" | "swap" | "parts" | "dot";

const BY_TYPE: Partial<Record<Element["type"], Picture>> = {
  Generator: "bolt",
  Load: "house",
  Store: "battery",
  StorageUnit: "battery",
  Link: "swap",
  Transformer: "swap",
  Composite: "parts",
};

const STORES: Picture[] = ["battery", "mountain", "water", "car"];

/** The technology of these, or null if they have none, or several. */
export function technologyOf(elements: Element[]): string | null {
  const [first, ...others] = new Set(
    elements.map(({ type, items }) => (type === "Composite" ? "" : String(items[0]?.values.carrier ?? ""))),
  );
  return first && others.length === 0 ? first : null;
}

export function pictureOf({ type, elements }: Pick<Group, "type" | "elements">): Picture {
  const technology = type === "Load" ? null : technologyOf(elements);
  const named = technology ? find(technology, "picture") : undefined;
  // A store of gas is no gas turbine.
  const isStore = type === "Store" || type === "StorageUnit";
  if (technology && isStore && !STORES.includes(named ?? "tank")) return "tank";
  return named || (BY_TYPE[type] ?? "dot");
}

/** What a bus shows: one group for each technology, or for each type if there are too many. */
export function byTechnology(elements: Element[], limit: number): Group[] {
  const kindOf = (element: Element) => [element.type, element.type === "Composite" ? element.name : technologyOf([element])].join("\n");
  const groups = [...Map.groupBy(elements, kindOf).values()];
  if (groups.length > limit) return grouped(elements, limit);
  return groups.map((members) => ({
    type: members[0]!.type,
    elements: members,
    items: members.flatMap(({ items }) => items),
    text: members.length > 1 ? `${members.length}` : members[0]!.name,
  }));
}
