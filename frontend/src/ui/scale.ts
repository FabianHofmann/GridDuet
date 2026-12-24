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
export function shortTime(snapshot: string): string {
  const [, period = "", date, clock] =
    /^(\d+ )?\d{4}-(\d\d-\d\d)T(\d\d:\d\d)/.exec(snapshot) ?? [];
  return date ? `${period}${date} ${clock}` : snapshot;
}

/** Bring values to the largest unit that keeps them readable, such as GWh for MWh. */
export function readable(values: (number | null)[], unit: "MW" | "MWh") {
  const largest = values.reduce<number>((most, v) => Math.max(most, Math.abs(v ?? 0)), 0);
  const steps = [
    [1e6, "T"],
    [1e3, "G"],
  ] as const;
  const [factor, prefix] = steps.find(([factor]) => largest >= 10 * factor) ?? [1, "M"];
  return { factor, unit: prefix + unit.slice(1) };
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
