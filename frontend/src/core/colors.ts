import { markOf, TYPES, type Element } from "./catalogue";
import type { Kind } from "./preview";

export type Rgb = [number, number, number];

const fromHex = (hex: string) =>
  [1, 3, 5].map((at) => Number.parseInt(hex.slice(at, at + 2), 16)) as Rgb;

export const ACCENT: Rgb = fromHex("#c2491d");
export const TYPE_COLORS = Object.fromEntries(
  [...TYPES, "Composite" as const].map((type) => [type, fromHex(markOf(type).color)]),
) as Record<Element["type"], Rgb>;
/** From no loading to full loading. It gets darker all the way, so it reads without hues, too. */
const LOADING = ["#5fbfe0", "#8a68b0", "#9c1550"];
const LOADING_STEPS = LOADING.map(fromHex);
/** The same colours for a legend. */
export const LOADING_GRADIENT = `linear-gradient(90deg, ${LOADING.join(", ")})`;

/** From a fall over no change to a rise. The middle is still visible on the map. */
const CHANGE = ["#1f5fa8", "#c9c2b7", "#b3202c"];
const CHANGE_STEPS = CHANGE.map(fromHex);
export const CHANGE_GRADIENT = `linear-gradient(90deg, ${CHANGE.join(", ")})`;
/** What only one of two cases has. */
export const UNCOMPARED: Rgb = fromHex("#e6e1d9");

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
export const scaleColor = (share: number) => between(LOADING_STEPS, share);

/** The colour of a change, from -1 for the largest fall to 1 for the largest rise. */
export const scaleChange = (share: number) => between(CHANGE_STEPS, (share + 1) / 2);

function between(steps: Rgb[], share: number): Rgb {
  const at = Math.min(1, Math.max(0, share)) * (steps.length - 1);
  const step = Math.min(Math.floor(at), steps.length - 2);
  const next = steps[step + 1]!;
  return steps[step]!.map((from, i) => Math.round(from + (next[i]! - from) * (at - step))) as Rgb;
}

/** Without a loading, a branch has the colour of its type. */
export const branchColor = (type: Element["type"], loading: number | null | undefined): Rgb =>
  loading == null ? TYPE_COLORS[type] : scaleColor(loading);

/** Whether text on it has to be dark. */
export const isLight = ([r, g, b]: Rgb) => 0.299 * r + 0.587 * g + 0.114 * b > 150;

export const css = (color: Rgb) => `rgb(${color.join(" ")})`;
