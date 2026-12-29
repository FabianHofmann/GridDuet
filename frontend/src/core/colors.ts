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

/** Areas on the map from the lowest value to the highest. No hue of the loading, which lies on top. */
const AREA = ["#f3ecc8", "#8fbf8a", "#1e6b5c"];
const AREA_STEPS = AREA.map(fromHex);
export const AREA_GRADIENT = `linear-gradient(90deg, ${AREA.join(", ")})`;
export const scaleArea = (share: number) => between(AREA_STEPS, share);
/** Areas that take more than they give, are even, and give more. */
const BALANCE = ["#a8602a", "#f4efe4", "#1e6b5c"];
const BALANCE_STEPS = BALANCE.map(fromHex);
export const BALANCE_GRADIENT = `linear-gradient(90deg, ${BALANCE.join(", ")})`;
/** From -1 for the most that is taken to 1. */
export const scaleBalance = (share: number) => between(BALANCE_STEPS, (share + 1) / 2);

/** Each layer of shapes. They are calm, because the network lies on top. */
const LAYERS = ["#a08a68", "#5f94b8", "#7f9f6a", "#a07fa6"].map(fromHex);
export const layerColor = (index: number) => LAYERS[index % LAYERS.length]!;
/** Neighbours. Four are mostly enough. */
const TINTS = ["#e0b04c", "#7fa8d1", "#8fbc7a", "#d18a86", "#a994cc", "#6fbdb4"].map(fromHex);
export const tintOf = (index: number) => TINTS[index % TINTS.length]!;

/** What the agent proposes. The same as in shell/theme.css. */
export const KIND_COLORS: Record<Kind, Rgb> = {
  added: fromHex("#2f7d4f"),
  changed: fromHex("#a5650c"),
  removed: fromHex("#b3261e"),
};

/** How much is left on the map of what is not selected. The network can still be read. */
export const FADED = 0.45;
/** For deck.gl: a colour, or what is left of it. `alpha` is that of the full colour. */
export const faded = (color: Rgb, isFaded: boolean, alpha = 255): [...Rgb, number] => [
  ...color,
  Math.round(isFaded ? alpha * FADED : alpha),
];

const mix = (from: Rgb, to: Rgb, share: number) =>
  from.map((value, i) => Math.round(value + (to[i]! - value) * share)) as Rgb;
const PAPER: Rgb = [252, 247, 241];
const INK: Rgb = [44, 37, 33];

/** The same hue, but visible on a line that has this colour. */
export const darker = (color: Rgb) => mix(color, INK, 0.45);

/** PyPSA takes every colour of matplotlib, so that a name such as "gold" is one, too. */
function toHex(color: string): string | null {
  if (/^#[\da-f]{6}$/i.test(color)) return color;
  if (typeof document === "undefined" || !CSS.supports("color", color)) return null;
  const context = document.createElement("canvas").getContext("2d")!;
  context.fillStyle = color;
  return /^#[\da-f]{6}$/.test(context.fillStyle) ? context.fillStyle : null;
}

/** The colour that a network gives to a carrier, dark enough for a thin line on the map. */
export function carrierColor(given: unknown): Rgb | null {
  const hex = typeof given === "string" ? toHex(given) : null;
  if (!hex) return null;
  let color = fromHex(hex);
  while (brightness(color) > 165) color = mix(color, INK, 0.08);
  return color;
}

/** From a pale tint of a colour, for no loading, to all of it. */
const tints = (color: Rgb) => [mix(color, PAPER, 0.65), color];
export const shade = (color: Rgb, share: number) => between(tints(color), share);
export const shadeGradient = (color: Rgb) => `linear-gradient(90deg, ${tints(color).map(css).join(", ")})`;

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
export const isLight = (color: Rgb) => brightness(color) > 150;
const brightness = ([r, g, b]: Rgb) => 0.299 * r + 0.587 * g + 0.114 * b;

export const css = (color: Rgb) => `rgb(${color.join(" ")})`;
