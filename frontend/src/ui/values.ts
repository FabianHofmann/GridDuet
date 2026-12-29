import type { Item, ValueChange } from "../core/generated";

/** A value of a component as text. */
export function format(value: Item["values"][string] | undefined): string {
  if (value === null || value === undefined || value === "") return "not set";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "number") return value.toLocaleString(undefined, { maximumSignificantDigits: 6 });
  return value === "inf" ? "∞" : value;
}

/** One side of a change. Of a time series, that is the mean. */
export const side = (value: ValueChange, which: "before" | "after") =>
  value[`series_${which}`] ? `∿ mean ${format(value[which])}` : format(value[which]);
