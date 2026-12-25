import { CATALOGUE, TYPES } from "./catalogue";
import type { ComponentType } from "./generated";
import type { Kind } from "./preview";

export type Rgb = [number, number, number];

const fromHex = (hex: string) =>
  [1, 3, 5].map((at) => Number.parseInt(hex.slice(at, at + 2), 16)) as Rgb;

export const ACCENT: Rgb = fromHex("#c2491d");
export const TYPE_COLORS = Object.fromEntries(
  TYPES.map((type) => [type, fromHex(CATALOGUE[type].color)]),
) as Record<ComponentType, Rgb>;
const LOW: Rgb = fromHex("#e3a567");
const HIGH: Rgb = fromHex("#7d2a12");

/** What the agent proposes. The same as in shell/theme.css. */
export const KIND_COLORS: Record<Kind, Rgb> = {
  added: fromHex("#2f7d4f"),
  changed: fromHex("#a5650c"),
  removed: fromHex("#b3261e"),
};

/** How much is left of what is not selected. The same as in shell/theme.css. */
export const FADED = 0.22;
/** For deck.gl: a colour, or what is left of it. `alpha` is that of the full colour. */
export const faded = (color: Rgb, isFaded: boolean, alpha = 255): [...Rgb, number] => [
  ...color,
  Math.round(isFaded ? alpha * FADED : alpha),
];

/** Without a loading, a branch has the colour of its type. */
export function branchColor(type: ComponentType, loading: number | null | undefined): Rgb {
  if (loading == null) return TYPE_COLORS[type];
  const share = Math.min(1, Math.max(0, loading));
  return LOW.map((low, i) => Math.round(low + (HIGH[i]! - low) * share)) as Rgb;
}

export const css = (color: Rgb) => `rgb(${color.join(" ")})`;
