import type { Attribute, Item } from "../../core/generated";

type Value = Attribute["default"];

/** A number if it is one. An empty text means that no value is set. */
export function parseCell(text: string): string | number | null {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  const number = Number(trimmed);
  return Number.isFinite(number) ? number : trimmed;
}

/**
 * The value of a cell for the server, or undefined if the text does not fit. An empty
 * number becomes the default, because PyPSA cannot calculate without one.
 */
export function toValue(text: string, attribute: Attribute): Value | undefined {
  const { kind } = attribute;
  if (kind === "text") return text.trim();
  if (kind !== "boolean" && text.trim() === "") return attribute.default;
  if (kind !== "boolean") return parseCell(text);
  const known: Record<string, boolean> = { true: true, "1": true, false: false, "0": false };
  return known[text.trim().toLowerCase()];
}

/** The column with the composite of each part. It says what is there, and cannot be edited. */
export const COMPOSITE: Attribute = {
  name: "composite",
  label: "Composite",
  kind: "text",
  unit: null,
  default: "",
  description: "The composite that it is a part of",
  required: false,
  time_series: false,
  own: "always",
};

export const valueOf = (item: Item, { name, default: usual }: Attribute): Value =>
  // Null is a value too: a number that is not set.
  name === "name" ? item.name : name === COMPOSITE.name ? (item.composite ?? "") : name in item.values ? item.values[name]! : usual;

/** Rows and columns of a block that was copied from a spreadsheet. */
export const parseBlock = (text: string): string[][] =>
  text
    .replace(/\r/g, "")
    .replace(/\n$/, "")
    .split("\n")
    .map((row) => row.split("\t"));

/** Numbers by size, everything else by its letters, and empty cells last. */
export function compare(a: Value, b: Value): number {
  const [x, y] = [a, b].map((v) => (v === "inf" ? Infinity : v === "-inf" ? -Infinity : v));
  const isEmpty = (v: unknown) => v === null || v === undefined || v === "";
  if (isEmpty(x) || isEmpty(y)) return Number(isEmpty(x)) - Number(isEmpty(y));
  if (typeof x === "number" && typeof y === "number") return x === y ? 0 : x - y;
  return String(x).localeCompare(String(y), undefined, { numeric: true });
}
