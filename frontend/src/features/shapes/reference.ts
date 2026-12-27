import { CATALOGUE } from "../../core/catalogue";
import type { ShapeFile } from "../../core/generated";

/** The shapes stand for the buses inside them, or for nothing. Else for what has their name. */
export const INSIDE = "inside", NOTHING = "nothing";
const BY_NAME = "name:";

export interface Reference {
  value: string;
  label: string;
}

/** What the shapes of a file can stand for if this property names them. */
export function references(file: ShapeFile, property: string): Reference[] {
  const matches = file.properties.find(({ name }) => name === property)?.matches ?? [];
  const inside = `${file.buses_inside} of ${file.buses} buses`;
  return [
    ...matches.map(({ refers_to, count }) => ({
      value: BY_NAME + refers_to,
      label: `${refers_to in CATALOGUE ? `The ${refers_to.toLowerCase()}` : `All buses with the ${refers_to}`} of this name (${count} of ${file.total} found)`,
    })),
    ...(property && file.buses_inside > 0 ? [{ value: INSIDE, label: `The buses inside it (${inside})` }] : []),
    { value: NOTHING, label: "Nothing, only draw it" },
  ];
}

/** The best of them: names that are known already, or else where the buses lie. */
export function usualReference(file: ShapeFile, property: string): string {
  const { name_property, refers_to } = file.suggested;
  if (refers_to && name_property === property) return BY_NAME + refers_to;
  const known = file.properties.find(({ name }) => name === property);
  const best = known?.matches[0];
  // Numbers can match by chance.
  const isNumber = known?.examples.every((text) => /^\d+$/.test(text));
  if (best && !isNumber && best.count * 2 >= file.total) return BY_NAME + best.refers_to;
  return references(file, property).find(({ value }) => !value.startsWith(BY_NAME))!.value;
}

/** The column or component type behind a choice, or null if there is none. */
export const nameOf = (reference: string) =>
  reference.startsWith(BY_NAME) ? reference.slice(BY_NAME.length) : null;

const PLURALS = Object.values(CATALOGUE).map(({ plural }) => plural);

/** A name for a new column of the buses, from that of the layer. `taken` are those that are there. */
export function columnFor(layer: string, taken: string[]): string {
  const name = layer.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[_\d]+|_+$/g, "");
  if (!name || /^shapes?$/.test(name)) return columnFor("area", taken);
  // PyPSA has tables with these names.
  const isTable = ["shapes", "location", ...PLURALS].some((table) => name === table || name.startsWith(`${table}_`));
  if (isTable) return columnFor(`area ${name}`, taken);
  return taken.includes(name) ? columnFor(`new ${name}`, taken) : name;
}
