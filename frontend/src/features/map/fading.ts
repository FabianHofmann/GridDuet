import type { Item } from "../../core/generated";

interface Drawing<Bus> {
  buses: Bus[];
  badges: { bus: Bus; items: Item[] }[];
  branches: { items: Item[] }[];
}

/**
 * What fades on the map while something is selected. What the agent proposes does not.
 * Nothing fades if no part of the selection is on the map, such as a carrier.
 */
export function fading<Bus extends { items: Item[] }>(
  { buses, badges, branches }: Drawing<Bus>,
  isSelected: (item: Item) => boolean,
  isProposed: (item: Item) => boolean,
  isBadgeShown: (bus: Bus) => boolean,
) {
  const isFading = [buses, badges, branches].some((all) =>
    all.some(({ items }) => items.some(isSelected)),
  );
  const isFaded = (items: Item[]) =>
    isFading && !items.some((item) => isSelected(item) || isProposed(item));
  const withAsset = new Set(
    isFading ? badges.filter(({ items }) => !isFaded(items)).map(({ bus }) => bus) : [],
  );
  return {
    isFading,
    isFaded,
    /** The bus of an asset that stands out keeps its name. */
    isNameFaded: (bus: Bus) => isFaded(bus.items) && !withAsset.has(bus),
    /** Without room for the badge of the asset, the dot of its bus stands for it. */
    isDotFaded: (bus: Bus) => isFaded(bus.items) && (isBadgeShown(bus) || !withAsset.has(bus)),
  };
}

/**
 * What to draw of the branches, with those that stand out last and so on top. Of the
 * faded ones between the same two places only one is left, because many faint lines on
 * top of each other look like a solid one.
 */
export function layered<Branch>(
  branches: Branch[],
  isFaded: (branch: Branch) => boolean,
  placesOf: (branch: Branch) => [string, string],
): Branch[] {
  const [faded, clear] = [branches.filter(isFaded), branches.filter((b) => !isFaded(b))];
  const pair = (branch: Branch) => placesOf(branch).sort().join("\n");
  // A map keeps the last one of each pair, which was on top before.
  return [...new Map(faded.map((branch) => [pair(branch), branch])).values(), ...clear];
}
