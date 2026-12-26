import type { Exchange } from "../core/generated";
import { formatShort, readable } from "./scale";

const amountOf = ({ amount }: Exchange) => (typeof amount === "number" ? amount : 0);

/** What a composite gives to a bus, such as `+9.6 GWh`, or takes from it. */
export function signed(exchange: Exchange): string {
  const amount = amountOf(exchange);
  const { factor, unit } = readable([amount], exchange.unit);
  const sign = amount > 0 ? "+" : amount < 0 ? "−" : "";
  return `${sign}${formatShort(Math.abs(amount) / factor)} ${unit}`;
}

/** The same as words. */
export function inWords(exchange: Exchange): string {
  const amount = amountOf(exchange);
  if (amount === 0) return `exchanges nothing with ${exchange.bus}`;
  const text = signed(exchange).slice(1);
  return amount > 0 ? `gives ${text} to ${exchange.bus}` : `takes ${text} from ${exchange.bus}`;
}

/** The sum of what a composite exchanges with several buses inside of another one. */
export function together(exchanges: Exchange[] = []): Exchange | undefined {
  const [first, ...others] = exchanges;
  // Tonnes and MWh do not add up.
  if (!first || others.some(({ unit }) => unit !== first.unit)) return first;
  return { ...first, amount: exchanges.reduce((sum, exchange) => sum + amountOf(exchange), 0) };
}
