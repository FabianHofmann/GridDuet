import { formatShort, readable } from "../../../ui/scale";

/** A value of the server, which sends what JSON has no number for as a text. */
export const number = (value: unknown) =>
  typeof value === "number" ? value : value === "inf" ? Infinity : value === "-inf" ? -Infinity : null;

/** The length of a mark. Nothing on a chart can be as long as an infinite capacity. */
export const extent = (value: unknown) => {
  const amount = number(value);
  return amount !== null && Number.isFinite(amount) ? amount : 0;
};

const LARGE = [
  [1e9, "billion"],
  [1e6, "million"],
  [1e3, "thousand"],
] as const;

/** What the values of a chart count, with the currency if it is known. */
export const unitOf = ({ unit, currency }: { unit: string; currency?: string | null }) => {
  const isMoney = unit === "" || unit.startsWith("per ");
  return isMoney && currency ? `${currency} ${unit}`.trim() : unit;
};

/** Bring values to a unit in which the largest one is easy to read. */
export function scaleOf(all: (number | null)[], data: { unit: string; currency?: string | null }) {
  const { unit, currency } = data;
  const values = all.filter((value) => value !== null && Number.isFinite(value));
  if (unit !== "") return readable(values, unitOf(data));
  const largest = values.reduce<number>((most, v) => Math.max(most, Math.abs(v ?? 0)), 0);
  const [factor, name] = LARGE.find(([factor]) => largest >= 10 * factor) ?? [1, ""];
  return { factor, unit: [name, currency].filter(Boolean).join(" ") };
}

/** Rounded for reading. What would be 0.00 or even -0.00 is just zero. */
export const show = (value: number | null, factor = 1) =>
  value === null || Number.isNaN(value) ? "–" : formatShort(Math.abs(value / factor) < 0.005 ? 0 : value / factor);

/** The outline of a slice, from one angle to another. Zero is at the top. */
export function slice(radius: number, from: number, to: number): string {
  const at = (angle: number) =>
    `${(radius * Math.sin(angle)).toFixed(2)} ${(-radius * Math.cos(angle)).toFixed(2)}`;
  const arc = (angle: number) => `A${radius} ${radius} 0 0 1 ${at(angle)}`;
  // An arc cannot end where it starts, also after rounding, so a large one is two.
  const middle = (from + to) / 2;
  const arcs = to - from > Math.PI ? arc(middle) + arc(to) : arc(to);
  // A full circle has no edge to its centre.
  return to - from >= 2 * Math.PI - 1e-6 ? `M${at(from)}${arcs}Z` : `M0 0L${at(from)}${arcs}Z`;
}

/**
 * The slices of a pie. With negative values there are two halves: what a place supplies
 * above, and what it takes below.
 */
export function slices(values: number[]) {
  const sum = (sign: number) => values.reduce((a, v) => a + Math.max(0, v * sign), 0);
  const [above, below] = [sum(1), sum(-1)];
  const isHalved = below > 0;
  const size = Math.max(above, below);
  // Both halves share a scale, so the smaller one does not fill its half.
  const turn = isHalved ? Math.PI : 2 * Math.PI;
  const angles = { up: isHalved ? -Math.PI / 2 : 0, down: Math.PI / 2 };
  const found = values.flatMap((value, part) => {
    if (value === 0 || size === 0) return [];
    const side = value > 0 ? "up" : "down";
    const from = angles[side];
    angles[side] += (Math.abs(value) / size) * turn;
    return [{ part, from, to: angles[side] }];
  });
  return { size, slices: found };
}

/** A table as text that spreadsheets can open. */
export function toCsv(rows: (string | number | null)[][]): string {
  const cell = (value: string | number | null) => {
    if (typeof value === "number") return String(value).replace("Infinity", "inf");
    // A spreadsheet would run a name that starts like a formula.
    const text = (value ?? "").replace(/^(?=[=+\-@\t\r])/, "'");
    return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  return rows.map((row) => row.map(cell).join(",")).join("\r\n") + "\r\n";
}
