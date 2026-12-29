import type { Item } from "../../core/generated";

const CO2 = /co2|carbon.?dioxide/i;

export interface Stores {
  carriers: string[];
  /** Whether a limit counts what is added to them already. If not, only their names say that they are for CO2. */
  isCounted: boolean;
}

/** The stores that a network brings its CO2 to, as PyPSA-Eur does. */
export function storesOfCarbon(items: Item[]): Stores {
  const factors = new Map(items.flatMap(({ type, name, values }) => (type === "Carrier" ? [[name, Number(values.co2_emissions ?? 0)]] : [])));
  const buses = new Map(items.flatMap(({ type, name, values }) => (type === "Bus" ? [[name, String(values.carrier ?? "AC")]] : [])));
  const fed = new Set(
    items.flatMap(({ type, values }) =>
      type === "Link" || type === "Process"
        ? Object.entries(values).flatMap(([key, bus]) => (/^bus[1-9]\d*$/.test(key) && bus ? [String(bus)] : []))
        : [],
    ),
  );
  const stores = items.filter(({ type, values }) => type === "Store" && values.carrier && fed.has(String(values.bus)));
  const named = (fits: (carrier: string, bus: string) => boolean) =>
    [...new Set(stores.flatMap(({ values }) => (fits(String(values.carrier), String(values.bus)) ? [String(values.carrier)] : [])))].sort();
  const counted = named((carrier) => (factors.get(carrier) ?? 0) < 0);
  if (counted.length) return { carriers: counted, isCounted: true };
  return { carriers: named((carrier, bus) => CO2.test(carrier) || CO2.test(buses.get(bus) ?? "")), isCounted: false };
}
