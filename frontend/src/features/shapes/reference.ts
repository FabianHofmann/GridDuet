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
      label: `${refers_to === "Bus" ? "The bus" : `All buses with the ${refers_to}`} of this name (${count} of ${file.total} found)`,
    })),
    ...(property && file.buses_inside > 0 ? [{ value: INSIDE, label: `The buses inside it (${inside})` }] : []),
    { value: NOTHING, label: "Nothing, only draw it" },
  ];
}

/** The best of them: names that are known already, or else where the buses lie. */
export function usualReference(file: ShapeFile, property: string): string {
  const { name_property, refers_to } = file.suggested;
  if (refers_to && name_property === property) return BY_NAME + refers_to;
  return references(file, property).find(({ value }) => !value.startsWith(BY_NAME))!.value;
}

/** The column or component type behind a choice, or null if there is none. */
export const nameOf = (reference: string) =>
  reference.startsWith(BY_NAME) ? reference.slice(BY_NAME.length) : null;

/** A name for a column of the buses, from that of the layer. */
export function columnFor(layer: string): string {
  const name = layer.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[_\d]+|_+$/g, "");
  // PyPSA has a table with this name.
  return !name || /^shapes?$/.test(name) ? "area" : name;
}
