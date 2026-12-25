const HOURS = { Year: 8760, Month: 730, Week: 168, Day: 24 };
export type Span = keyof typeof HOURS | "All";


const ISO_DATE = /^\d{4}-\d\d-\d\d/;

/** How many snapshots each span has, for the spans that are shorter than the whole. */
export function spans({ count, first, last }: { count: number; first: string; last: string }) {
  if (!ISO_DATE.test(first) || !ISO_DATE.test(last)) return [];
  const hours = (Date.parse(last) - Date.parse(first)) / 3_600_000 / (count - 1);
  if (!(hours > 0)) return [];
  return Object.entries(HOURS)
    .map(([name, length]) => [name as Span, Math.round(length / hours)] as const)
    .filter(([, length]) => length >= 2 && length < count);
}
