/** What adds up over time at a bus, such as MWh or t. The server does the same in `units.py`. */
export function amountOf(unit: unknown): string {
  const text = (typeof unit === "string" ? unit.trim() : "").split(/[_\s/-]/)[0]!;
  if (["", "None", "nan"].includes(text)) return "MWh";
  // Also `mwh`, `MWhel` or `GWth`.
  const prefix = /^([kmgt])wh?(el|th|lhv|hhv)?$/i.exec(text)?.[1]?.toLowerCase();
  return prefix ? `${prefix === "k" ? prefix : prefix.toUpperCase()}Wh` : text;
}

/** The unit of a flow, such as MW or t/h. */
export const rateOf = (amount: string) => (amount.endsWith("Wh") ? amount.slice(0, -1) : `${amount}/h`);
