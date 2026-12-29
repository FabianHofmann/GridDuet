import type { Item } from "../../core/generated";

const CO2 = /co2|carbon.?dioxide/i;
/** What is kept out of the air. */
const KEPT = /stor|sequest|captur|ccu?s/i;
/** What a limit counts: what goes through generators, and what is taken out of storage. */
export const BURN = new Set<string>(["Generator", "Store", "StorageUnit"]);

export interface Stores {
  carriers: string[];
  /** Whether a limit counts what is added to them already. If not, only their names say that they are for CO2. */
  isCounted: boolean;
  /** Fuels that bring what they emit to a store that counts, wherever there is some of them. */
  tracked: string[];
}

const byName = <T>(items: Item[], type: string, value: (values: Item["values"]) => T) =>
  new Map(items.flatMap((item) => (item.type === type ? [[item.name, value(item.values)] as const] : [])));

interface Flow {
  /** The first bus of a link, and what a process takes most of. */
  main: string;
  gives: string[];
  isLink: boolean;
}

function flowOf({ type, values, series_attributes }: Item): Flow | null {
  if (type !== "Link" && type !== "Process") return null;
  if (values.active === false) return null;
  const isLink = type === "Link";
  const ports = Object.entries(values).flatMap(([key, bus]) => {
    const port = /^bus(\d+)$/.exec(key)?.[1];
    if (port === undefined || !bus) return [];
    if (isLink && port === "0") return [{ bus: String(bus), rate: -1 }];
    const attribute = isLink ? `efficiency${port === "1" ? "" : port}` : `rate${port}`;
    // The page does not have the series here. Most give something.
    const rate = series_attributes?.includes(attribute) ? 1 : Number(values[attribute] ?? (port === "0" ? -1 : 1));
    return [{ bus: String(bus), rate }];
  });
  const main = isLink ? values.bus0 : ports.filter(({ rate }) => rate < 0).sort((a, b) => a.rate - b.rate)[0]?.bus;
  return main ? { main: String(main), gives: ports.filter(({ rate }) => rate > 0).map(({ bus }) => bus), isLink } : null;
}

/** The stores that a network brings its CO2 to, as PyPSA-Eur does. */
export function storesOfCarbon(items: Item[]): Stores {
  const factors = byName(items, "Carrier", (values) => Number(values.co2_emissions ?? 0));
  const carriers = byName(items, "Bus", (values) => String(values.carrier ?? "AC"));
  const flows = items.flatMap((item) => flowOf(item) ?? []);
  const fed = new Set(flows.flatMap(({ gives }) => gives));
  const stores = items.filter(({ type, values }) => type === "Store" && values.active !== false && values.carrier && fed.has(String(values.bus)));
  const named = (found: Item[]) => [...new Set(found.map(({ values }) => String(values.carrier)))].sort();

  const counted = stores.filter(({ values }) => (factors.get(String(values.carrier)) ?? 0) < 0);
  if (counted.length === 0) {
    const isForAir = ({ values }: Item) => {
      const names = [String(values.carrier), carriers.get(String(values.bus)) ?? "", String(values.bus)];
      return !(factors.get(names[0]!) ?? 0) && names.slice(0, 2).some((name) => CO2.test(name)) && !names.some((name) => KEPT.test(name));
    };
    return { carriers: named(stores.filter(isForAir)), isCounted: false, tracked: [] };
  }

  const air = new Set(counted.map(({ values }) => String(values.bus)));
  const [plants, others] = [flows.filter(({ gives }) => gives.some((bus) => air.has(bus))), flows.filter(({ gives }) => !gives.some((bus) => air.has(bus)))];
  // From here, a fuel gets to a plant that brings its CO2 to the store. Pipelines may be in between.
  const upstream = new Set(plants.map(({ main }) => main));
  const pipes = others.filter(({ main, gives, isLink }) => {
    const what = carriers.get(main) ?? "AC";
    return isLink && what !== "AC" && gives[0] !== undefined && carriers.get(gives[0]) === what;
  });
  for (let before = -1; before !== upstream.size; ) {
    before = upstream.size;
    for (const { main, gives } of pipes) if (upstream.has(gives[0]!)) upstream.add(main);
  }
  const sources = items.filter(({ type, values }) => BURN.has(type) && values.active !== false && values.carrier);
  const loose = new Set(sources.filter(({ values }) => !upstream.has(String(values.bus))).map(({ values }) => String(values.carrier)));
  return { carriers: named(counted), isCounted: true, tracked: named(sources).filter((carrier) => !loose.has(carrier)) };
}
