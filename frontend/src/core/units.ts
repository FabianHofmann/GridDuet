/** What adds up over time at a bus, such as MWh or t. The server does the same in `units.py`. */
export function amountOf(unit: unknown): string {
  const text = (typeof unit === "string" ? unit.trim() : "").split(/[_\s]/)[0]!.replace(/\/h$/, "");
  if (["", "None", "nan"].includes(text)) return "MWh";
  return text.endsWith("W") ? `${text}h` : text;
}

/** The unit of a flow, such as MW or t/h. */
export const rateOf = (amount: string) => (amount.endsWith("Wh") ? amount.slice(0, -1) : `${amount}/h`);
