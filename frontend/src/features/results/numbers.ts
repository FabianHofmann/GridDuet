import type { ResultTables } from "../../core/generated";

export type Table = ResultTables["tables"][number];
export type Column = Table["columns"][number];

/** Infinite values come as the text "inf". */
export const format = (value: string | number | null | undefined, digits = 0) =>
  value == null
    ? "–"
    : typeof value === "string"
      ? value
      : value.toLocaleString(undefined, {
          minimumFractionDigits: digits,
          maximumFractionDigits: digits,
        });

/** A value with its unit, if that differs between the rows. */
export function formatter(column: Column, rows: Table["rows"]) {
  const text = numberFormatter(column, rows);
  const { unit_key: unit } = column;
  return (row: Table["rows"][number]) => (unit ? `${text(row)} ${row[unit] ?? ""}` : text(row));
}

/** Small amounts need decimals, but all rows of a column should have the same. */
function numberFormatter({ key, kind }: Column, rows: Table["rows"]) {
  if (kind === "price") return (row: Table["rows"][number]) => format(row[key], 2);
  if (kind === "share")
    return ({ [key]: value }: Table["rows"][number]) =>
      typeof value === "number" ? `${format(value * 100)} %` : format(value);
  const largest = rows.reduce((most, row) => {
    const value = row[key];
    return typeof value === "number" ? Math.max(most, Math.abs(value)) : most;
  }, 0);
  const digits = largest === 0 || largest >= 100 ? 0 : largest >= 10 ? 1 : 2;
  return (row: Table["rows"][number]) => format(row[key], digits);
}

