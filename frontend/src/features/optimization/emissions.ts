import type { Item, Period } from "../../core/generated";

const CO2 = /co2|carbon.?dioxide/i;
/** What is kept out of the air. */
const KEPT = /stor|sequest|captur|cc(s|us?)(?![a-z])/i;
/** What a limit counts: what goes through generators, and what is taken out of storage. */
export const BURN = new Set<string>(["Generator", "Store", "StorageUnit"]);

export interface Stores {
  carriers: string[];
  /** Whether a limit counts what is added to them already. If not, only their names say that they are for CO2. */
  isCounted: boolean;
  /** Fuels that bring all that they emit to a store that counts. */
  tracked: string[];
  /** Those that also go to where nothing is brought to the store. */
  partly: string[];
}

const byName = <T>(items: Item[], type: string, value: (values: Item["values"]) => T) =>
  new Map(items.flatMap((item) => (item.type === type ? [[item.name, value(item.values)] as const] : [])));

interface Flow {
  /** The first bus of a link, and what a process takes most of. */
  main: string;
  takes: string[];
  gives: string[];
  isLink: boolean;
  isTwoWay: boolean;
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
  if (!main) return null;
  const where = (fits: (rate: number) => boolean) => ports.filter(({ rate }) => fits(rate)).map(({ bus }) => bus);
  const isTwoWay = isLink && (Number(values.p_min_pu ?? 0) < 0 || (series_attributes?.includes("p_min_pu") ?? false));
  return { main: String(main), takes: where((rate) => rate < 0), gives: where((rate) => rate > 0), isLink, isTwoWay };
}

type Pipe = readonly [from: string, to: string];

/** Where something can get to from these buses. */
function reach(buses: string[], pipes: Pipe[]): Set<string> {
  const found = new Set(buses);
  for (let before = -1; before !== found.size; ) {
    before = found.size;
    for (const [from, to] of pipes) if (found.has(from)) found.add(to);
  }
  return found;
}

/**
 * The stores that a network brings its CO2 to, as PyPSA-Eur does. `check_double` of the server
 * follows the fuels in the same way.
 */
export function storesOfCarbon(items: Item[], periods: Pick<Period, "years">[] = []): Stores {
  const factors = byName(items, "Carrier", (values) => Number(values.co2_emissions ?? 0));
  const carriers = byName(items, "Bus", (values) => String(values.carrier ?? "AC"));
  const flows = items.flatMap((item) => flowOf(item) ?? []);
  const fed = new Set(flows.flatMap(({ main, gives, isTwoWay }) => (isTwoWay ? [main, ...gives] : gives)));
  const stores = items.filter(({ type, values }) => type === "Store" && values.active !== false && values.carrier && fed.has(String(values.bus)));
  const named = (found: Item[]) => [...new Set(found.map(({ values }) => String(values.carrier)))].sort();

  // It ends as it began, so what is added to it is zero in sum, unless the periods have different weights.
  const isEqual = new Set(periods.map(({ years }) => years)).size <= 1;
  const isCyclic = ({ values }: Item) => (isEqual && values.e_cyclic === true && !(periods.length > 0 && values.e_initial_per_period === true)) || (periods.length > 0 && values.e_cyclic_per_period === true);
  const counted = stores.filter((store) => !isCyclic(store)).filter(({ values }) => (factors.get(String(values.carrier)) ?? 0) < 0);
  if (counted.length === 0) {
    const isForAir = ({ values }: Item) => {
      const names = [String(values.carrier), carriers.get(String(values.bus)) ?? "", String(values.bus)];
      return !(factors.get(names[0]!) ?? 0) && names.slice(0, 2).some((name) => CO2.test(name)) && !names.some((name) => KEPT.test(name));
    };
    return { carriers: named(stores.filter(isForAir)), isCounted: false, tracked: [], partly: [] };
  }

  const isPipe = ({ main, gives, isLink }: Flow) => {
    const what = carriers.get(main) ?? "AC";
    return isLink && what !== "AC" && gives[0] !== undefined && carriers.get(gives[0]) === what;
  };
  const ways = (of: Flow[]) =>
    of.filter(isPipe).flatMap(({ main, gives, isTwoWay }): Pipe[] => [[main, gives[0]!], ...(isTwoWay ? [[gives[0]!, main] as const] : [])]);
  // What comes to another place for CO2 can get to the store from there.
  const air = reach(
    counted.map(({ values }) => String(values.bus)),
    ways(flows).map(([from, to]) => [to, from]),
  );
  const emits = ({ gives }: Flow) => gives.some((bus) => air.has(bus));
  const mains = new Set(flows.filter(emits).map(({ main }) => main));
  const pipes = ways(flows.filter((flow) => !emits(flow)));
  const elsewhere = new Set(flows.filter((flow) => !emits(flow) && !isPipe(flow)).flatMap(({ takes }) => takes));
  for (const { type, values } of items)
    if (["Load", "Line", "Transformer"].includes(type) && values.active !== false)
      for (const bus of [values.bus, values.bus0, values.bus1]) if (bus) elsewhere.add(String(bus));

  const sources = new Map<string, string[]>();
  for (const { type, values } of items)
    if (BURN.has(type) && values.active !== false && values.carrier)
      sources.set(String(values.carrier), [...(sources.get(String(values.carrier)) ?? []), String(values.bus)]);
  const [tracked, partly]: string[][] = [[], []];
  for (const [carrier, buses] of [...sources].sort(([a], [b]) => (a < b ? -1 : 1))) {
    const reached = [...reach(buses, pipes)];
    if (reached.some((bus) => mains.has(bus))) (reached.some((bus) => elsewhere.has(bus)) ? partly! : tracked!).push(carrier);
  }
  return { carriers: named(counted), isCounted: true, tracked: tracked!, partly: partly! };
}
