import type { Statistics } from "../../core/generated";
import { format } from "../../ui/scale";

export type Previous = NonNullable<Statistics["previous"]>;

export const SAME = "no change";

/** How a number has changed since the run before, or null if it cannot be said. */
export function changeOf(now: unknown, before: unknown): string | null {
  if (typeof now !== "number" || typeof before !== "number") return null;
  const difference = now - before;
  if (Math.abs(difference) <= 1e-6 * Math.max(Math.abs(now), Math.abs(before), 1e-9)) return SAME;
  if (before === 0) return "was 0";
  const share = (100 * difference) / Math.abs(before);
  if (Math.abs(share) < 0.05) return share > 0 ? "+<0.1 %" : "−<0.1 %";
  if (Math.abs(share) >= 1000) return share > 0 ? "much more" : "much less";
  return `${share > 0 ? "+" : "−"}${format(Math.abs(share), Math.abs(share) < 10 ? 1 : 0)} %`;
}

/** For how much time the numbers are: `1 year`, `7 days` or `24 h`. */
export function lengthOf(hours: unknown): string | null {
  if (typeof hours !== "number" || hours <= 0) return null;
  const years = [8760, 8784].map((year) => hours / year).find((count) => Math.abs(count - Math.round(count)) < 1e-6);
  if (years) return years < 1.5 ? "1 year" : `${Math.round(years)} years`;
  const days = hours / 24;
  if (days >= 2 && Math.abs(days - Math.round(days)) < 1e-6) return `${Math.round(days)} days`;
  return `${format(hours, Number.isInteger(hours) ? 0 : 1)} h`;
}

/** Whether the main numbers are those of the run before. */
export const isSameAs = (now: Statistics, before: Previous) =>
  [
    [now.total_cost, before.total_cost],
    ...now.prices.map(({ bus_carrier, price }) => [price, before.prices.find((one) => one.bus_carrier === bus_carrier)?.price]),
    ...now.demand.map(({ unit, amount }) => [amount, before.demand.find((one) => one.unit === unit)?.amount]),
  ].every(([a, b]) => a === b || changeOf(a, b) === SAME);

/** In the time of this computer. */
export const clock = (time: string | null) =>
  time ? ` at ${new Date(time).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hour12: false })}` : "";
