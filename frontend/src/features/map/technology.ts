import { grouped, type Element, type Group } from "../../core/catalogue";

/** The pictures that a component can have on the map. */
export type Picture =
  | "wind" | "sun" | "atom" | "leaf" | "factory" | "flame" | "mountain" | "water" | "battery" | "tank"
  | "heat" | "car" | "ship" | "plane" | "cloud" | "oil" | "bolt" | "house" | "swap" | "parts" | "dot";

/** The first one that fits the name of a technology counts. */
const BY_NAME: [RegExp, Picture][] = [
  [/wind/i, "wind"],
  [/solar|\bpv\b|\bcsp\b/i, "sun"],
  [/nuclear|uranium/i, "atom"],
  [/heat|boiler|\bchp\b|resistive/i, "heat"],
  [/batter/i, "battery"],
  [/bio|waste/i, "leaf"],
  [/\bev\b|bev|v2g|transport/i, "car"],
  [/shipping/i, "ship"],
  [/aviation|kerosene/i, "plane"],
  [/co2|\bdac\b|sequest|emission/i, "cloud"],
  [/pumped|\bphs\b/i, "mountain"],
  [/hydro(?!gen)|river|\bror\b|reservoir/i, "water"],
  [/coal|lignite/i, "factory"],
  [/\boil\b|naphtha|methanol|fischer/i, "oil"],
  [/gas|[oc]cgt|methan/i, "flame"],
];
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
  const named = technology ? BY_NAME.find(([name]) => name.test(technology))?.[1] : undefined;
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
