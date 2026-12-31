/** About `count` round values that enclose a range. */
export function ticks(low: number, high: number, count = 3): number[] {
  const rough = (high - low) / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= rough)!;
  const first = Math.floor(low / step);
  const last = Math.ceil(high / step);
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step);
}

/** The month, day and hour of a snapshot, or its name if it has no date.
    With an investment period, that comes first. */
export function shortTime(snapshot: string, withYear = false): string {
  const [, period = "", year, date, clock] =
    /^(\d+ )?(\d{4}-)(\d\d-\d\d)T(\d\d:\d\d)/.exec(snapshot) ?? [];
  return date ? `${period}${withYear ? year : ""}${date} ${clock}` : snapshot;
}

/** Whether a time spans several years, so that a date without its year says too little.
    Investment periods come before a date anyway. */
export function hasYears(first = "", last = ""): boolean {
  const [from, to] = [first, last].map((name) => /^\d{4}(?=-\d\d-\d\dT)/.exec(name)?.[0]);
  return from !== undefined && to !== undefined && from !== to;
}

const HOUR = 3_600_000;
/** Whether the clock of a snapshot says day or night, or null if there is no clock, or the steps
    are half a day long on average. The hours are those of the network, without its place or season. */
export function dayOrNight(snapshot: string, { count, first, last }: { count: number; first: string; last: string }) {
  const [, hour] = /^(?:\d+ )?\d{4}-\d\d-\d\dT(\d\d):/.exec(snapshot) ?? [];
  const [from, to] = [first, last].map((name) => Date.parse(`${name.replace(/^\d+ /, "")}Z`));
  // Written this way, a time that cannot be read counts as too long, too.
  if (!hour || !((to! - from!) / (count - 1) < 12 * HOUR)) return null;
  return Number(hour) >= 6 && Number(hour) < 20 ? "day" : "night";
}

/** What each point of a chart over time stands for, or null if that is one snapshot. */
export function meanOf({ mean_of, hours_each }: { mean_of: number; hours_each: number | string | null }) {
  if (mean_of < 2) return null;
  return typeof hours_each === "number"
    ? `mean of ${hours_each.toLocaleString(undefined, { maximumSignificantDigits: 3 })} h`
    : `mean of ${mean_of} snapshots`;
}

/** About the width of a character below a chart, in pixels. */
const CHARACTER = 6.5;

/** Both ends of an axis of time, shorter if they would overlap: only what tells them apart. */
export function shortEnds(first: string, last: string, room: number): [string, string] {
  const fits = (a: string, b: string) => (a.length + b.length + 2) * CHARACTER <= room;
  if (fits(first, last)) return [first, last];
  const [a, b] = [first, last].map((end) => {
    const at = end.lastIndexOf(" ");
    return [end.slice(0, Math.max(at, 0)), end.slice(at + 1)] as const;
  }) as [readonly [string, string], readonly [string, string]];
  const same = a[0] === b[0];
  if (same && fits(first, b[1])) return [first, b[1]];
  return same || !a[0] || !b[0] ? [a[1], b[1]] : [a[0], b[0]];
}

/** A million and a thousand of a unit. */
const LARGER: Record<string, readonly [string, string]> = {
  MW: ["TW", "GW"],
  MWh: ["TWh", "GWh"],
  t: ["Mt", "kt"],
  "t/h": ["Mt/h", "kt/h"],
  "MW km": ["TW km", "GW km"],
  "t/h km": ["Mt/h km", "kt/h km"],
};

/** Bring values to the largest unit that keeps them readable, such as GWh for MWh. */
export function readable(values: (number | null)[], unit: string) {
  const larger = LARGER[unit];
  if (!larger) return { factor: 1, unit };
  const largest = values.reduce<number>((most, v) => Math.max(most, Math.abs(v ?? 0)), 0);
  const steps = [
    [1e6, larger[0]],
    [1e3, larger[1]],
  ] as const;
  const [factor, name] = steps.find(([factor]) => largest >= 10 * factor) ?? [1, unit];
  return { factor, unit: name };
}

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

export const format = (value: number, digits = 0) =>
  value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });

/** Decimals only for small values. */
export const formatShort = (value: number) => {
  const size = Math.abs(value);
  return format(value, size === 0 || size >= 100 ? 0 : size >= 10 ? 1 : 2);
};
