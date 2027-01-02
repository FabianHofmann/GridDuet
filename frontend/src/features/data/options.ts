import type { Actions, DataRecipe } from "../../core/generated";

type Given = Actions["prepare_network"]["arguments"];
export type Demand = NonNullable<Given["demand"]>;
export type Plants = NonNullable<Given["power_plants"]>;
export type Costs = NonNullable<Given["costs"]>;
export type Technology = NonNullable<NonNullable<Costs["technologies"]>[string]>;

/** Codes or names, with commas between them. Nothing means all that the buses have. */
export function readCountries(text: string): string[] | null {
  const found = text.split(/[,;]/).map((each) => each.trim()).filter(Boolean);
  return found.length > 0 ? found : null;
}

/** The only country of the buses says where the network is, so nobody has to. */
export const usualColumn = ({ country_columns: columns }: Pick<DataRecipe, "country_columns">) =>
  (columns.find(({ name }) => name === "country") ?? columns[0])?.name ?? "country";

/** What to send: only what differs from what a carrier gets by itself. */
export function readTechnologies(
  carriers: DataRecipe["carriers"],
  chosen: Record<string, Technology | null>,
): Record<string, Technology | null> | null {
  const found = carriers.flatMap(({ carrier, technology }) =>
    carrier in chosen && chosen[carrier] !== technology ? [[carrier, chosen[carrier]!] as const] : [],
  );
  return found.length > 0 ? Object.fromEntries(found) : null;
}

/** All of them is the same as no choice, which also holds for what a later version adds. */
export const readKinds = (kinds: string[], left: ReadonlySet<string>) =>
  left.size === 0 ? null : kinds.filter((kind) => !left.has(kind));
