import { CATALOGUE, isBusAttribute } from "../../core/catalogue";
import type { Item, Ref } from "../../core/generated";

export interface Extension {
  label: string;
  /** What is selected then, with what is selected now. */
  items: Item[];
}

const id = ({ type, name }: Ref) => `${type}/${name}`;
const carrierOf = ({ type, values }: Item) => `${type}/${values.carrier ?? ""}`;
const busesOf = ({ type, name, values }: Item) =>
  type === "Bus"
    ? [name]
    : Object.entries(values)
        .filter(([key, bus]) => isBusAttribute(key) && bus)
        .map(([, bus]) => String(bus));

/** Groups that a selection can grow to, such as everything with the same carrier. */
export function extensions(all: Item[], selection: Ref[]): Extension[] {
  const chosen = new Set(selection.map(id));
  const selected = all.filter((item) => chosen.has(id(item)));
  if (selected.length === 0) return [];
  const types = new Set(selected.map(({ type }) => type));
  const carriers = new Set(selected.filter(({ values }) => values.carrier).map(carrierOf));
  const buses = new Set(selected.flatMap(busesOf));
  const [type] = types;
  const grow = (label: string, belongs: (item: Item) => boolean): Extension => ({
    label,
    items: all.filter((item) => chosen.has(id(item)) || belongs(item)),
  });
  const found = [
    grow(
      carriers.size > 1 ? "Same carriers" : "Same carrier",
      (item) => carriers.has(carrierOf(item)),
    ),
    grow(buses.size > 1 ? "All at these buses" : "All at this bus", (item) =>
      busesOf(item).some((bus) => buses.has(bus)),
    ),
  ];
  if (types.size === 1 && type)
    found.push(
      grow(`All ${CATALOGUE[type].plural.replaceAll("_", " ")}`, (item) => item.type === type),
    );
  // Two ways to the same selection are one too many.
  const known = new Set([JSON.stringify(selected.map(id))]);
  return found.filter(({ items }) => {
    const key = JSON.stringify(items.map(id));
    return !known.has(key) && known.add(key);
  });
}
