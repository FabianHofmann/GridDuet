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
/** From no loading to full loading. It gets darker all the way, so it reads without hues, too. */
const LOADING = ["#5fbfe0", "#8a68b0", "#9c1550"];
const LOADING_STEPS = LOADING.map(fromHex);
/** The same colours for a legend. */
export const LOADING_GRADIENT = `linear-gradient(90deg, ${LOADING.join(", ")})`;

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

/** The colour of the loading, or of another value, from 0 for the lowest to 1 for the highest. */
export function scaleColor(share: number): Rgb {
  const at = Math.min(1, Math.max(0, share)) * (LOADING_STEPS.length - 1);
  const step = Math.min(Math.floor(at), LOADING_STEPS.length - 2);
  const next = LOADING_STEPS[step + 1]!;
  return LOADING_STEPS[step]!.map((from, i) =>
    Math.round(from + (next[i]! - from) * (at - step)),
  ) as Rgb;
}

/** Without a loading, a branch has the colour of its type. */
export const branchColor = (type: ComponentType, loading: number | null | undefined): Rgb =>
  loading == null ? TYPE_COLORS[type] : scaleColor(loading);

export const css = (color: Rgb) => `rgb(${color.join(" ")})`;
