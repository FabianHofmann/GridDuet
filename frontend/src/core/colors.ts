import { markOf, TYPES, type Element } from "./catalogue";
import type { Kind } from "./preview";

export type Rgb = [number, number, number];

const fromHex = (hex: string) =>
  [1, 3, 5].map((at) => Number.parseInt(hex.slice(at, at + 2), 16)) as Rgb;

/** Colours that look different in the dark. Those of the page itself are in shell/theme.css. */
const LIGHT = {
  accent: "#c2491d",
  /** Text on the map, and the outline around what is drawn there. */
  ink: "#2c2521",
  paper: "#ffffff",
  /** What a colour fades to if there is little of it. */
  pale: "#fcf7f1",
  /** From no loading to full loading. It gets darker all the way, so it reads without hues, too. */
  loading: ["#5fbfe0", "#8a68b0", "#9c1550"],
  /** From a fall over no change to a rise. The middle is still visible on the map. */
  change: ["#1f5fa8", "#c9c2b7", "#b3202c"],
  /** What only one of two cases has. */
  uncompared: "#e6e1d9",
  /** Areas on the map from the lowest value to the highest. No hue of the loading, which lies on top. */
  area: ["#f3ecc8", "#8fbf8a", "#1e6b5c"],
  /** Areas that take more than they give, are even, and give more. */
  balance: ["#a8602a", "#f4efe4", "#1e6b5c"],
  /** Values below zero, at zero and above it, in a chart. */
  signed: ["#1b64be", "#efefef", "#c2491d"],
  /** Each layer of shapes. They are calm, because the network lies on top. */
  layers: ["#a08a68", "#5f94b8", "#7f9f6a", "#a07fa6"],
  /** What the agent proposes. The same as in shell/theme.css. */
  added: "#2f7d4f",
  changed: "#a5650c",
  removed: "#b3261e",
  /** The colours of the types that are too dark for the other background. */
  types: {} as Partial<Record<Element["type"], string>>,
};

/** The same meanings on a dark background. What is much is bright there, and not dark. */
const DARK: typeof LIGHT = {
  accent: "#e4e2d8",
  ink: "#e6e8e6",
  paper: "#222425",
  pale: "#3b3d3e",
  loading: ["#4d7f95", "#9c8fc4", "#f4b3c0"],
  change: ["#5b9fe8", "#5d5f5f", "#f0616b"],
  uncompared: "#454748",
  area: ["#3b3d3e", "#3f7560", "#6cc0a0"],
  balance: ["#c98848", "#3b3d3e", "#4fb09a"],
  signed: ["#5b9fe8", "#3b3d3e", "#f0824f"],
  layers: ["#8b9699", "#5f94b8", "#7f9f6a", "#a07fa6"],
  added: "#62bd8c",
  changed: "#d9a650",
  removed: "#f08379",
  types: { Bus: "#56738a", Composite: "#e4e2d8" },
};

const gradient = (steps: Rgb[]) => `linear-gradient(90deg, ${steps.map(css).join(", ")})`;

function paletteOf(isDark: boolean) {
  const given = isDark ? DARK : LIGHT;
  const [loading, change, area, balance, signed] = [given.loading, given.change, given.area, given.balance, given.signed].map(
    (steps) => steps.map(fromHex),
  ) as [Rgb[], Rgb[], Rgb[], Rgb[], Rgb[]];
  return {
    isDark,
    accent: fromHex(given.accent),
    ink: fromHex(given.ink),
    paper: fromHex(given.paper),
    pale: fromHex(given.pale),
    uncompared: fromHex(given.uncompared),
    loading,
    change,
    area,
    balance,
    signed,
    layers: given.layers.map(fromHex),
    /** What the agent proposes. */
    kinds: { added: fromHex(given.added), changed: fromHex(given.changed), removed: fromHex(given.removed) } satisfies Record<Kind, Rgb>,
    types: Object.fromEntries(
      [...TYPES, "Composite" as const].map((type) => {
        const own = given.types[type];
        const color = fromHex(own ?? markOf(type).color);
        return [type, isDark && !own ? lifted(color) : color];
      }),
    ) as Record<Element["type"], Rgb>,
    /** The same colours for a legend. */
    gradients: { loading: gradient(loading), change: gradient(change), area: gradient(area), balance: gradient(balance) },
  };
}

let current: ReturnType<typeof paletteOf> | undefined;
/** The colours for the look of the page now. Read them while you draw, and do not keep them. */
export const palette = () => (current ??= paletteOf(false));
/** Only core/theme.ts calls this. A view that keeps what it has drawn depends on `useTheme`. */
export const choosePalette = (isDark: boolean) => {
  current = paletteOf(isDark);
};

export const scaleArea = (share: number) => between(palette().area, share);
/** From -1 for the most that is taken to 1. */
export const scaleBalance = (share: number) => between(palette().balance, (share + 1) / 2);
/** From -1 for the lowest value below zero to 1. */
export const scaleSigned = (share: number) => between(palette().signed, (share + 1) / 2);

export const layerColor = (index: number) => palette().layers[index % palette().layers.length]!;
/** Neighbours. Four are mostly enough. */
const TINTS = ["#e0b04c", "#7fa8d1", "#8fbc7a", "#d18a86", "#a994cc", "#6fbdb4"].map(fromHex);
export const tintOf = (index: number) => TINTS[index % TINTS.length]!;

/** How much is left on the map of what is not selected. The network can still be read. */
export const FADED = 0.45;
/** For deck.gl: a colour, or what is left of it. `alpha` is that of the full colour. */
export const faded = (color: Rgb, isFaded: boolean, alpha = 255): [...Rgb, number] => [
  ...color,
  Math.round(isFaded ? alpha * FADED : alpha),
];

const mix = (from: Rgb, to: Rgb, share: number) =>
  from.map((value, i) => Math.round(value + (to[i]! - value) * share)) as Rgb;
/** Text on a light colour, in each look of the page. */
export const DARK_TEXT: Rgb = fromHex(LIGHT.ink);
export const LIGHT_TEXT: Rgb = [255, 255, 255];

/** The same hue, but visible on a line that has this colour. */
export const stronger = (color: Rgb) => mix(color, palette().ink, 0.45);

/** A warm grey, such as that of the demand, would look brown in the dark. It gets plain, and stays as bright. */
function plain(color: Rgb): Rgb {
  const [r, g, b] = color;
  const grey = Math.round(brightness(color));
  return r >= g && g >= b && r - b < Math.min(36, 0.3 * r) ? [grey, grey, grey] : color;
}

/** The same hue, but bright enough for a dark background. */
function lifted(color: Rgb): Rgb {
  let found = plain(color);
  while (brightness(found) < 105) found = mix(found, LIGHT_TEXT, 0.06);
  return found;
}

/** A colour that the server gives to a part of a chart, such as the black of coal, so that one can see it. */
export function visible(color: string): string {
  // A variable of the style sheet has a dark value already, and a canvas does not know it.
  const hex = palette().isDark && !color.startsWith("var(") ? toHex(color) : null;
  return hex ? css(lifted(fromHex(hex))) : color;
}

/** PyPSA takes every colour of matplotlib, so that a name such as "gold" is one, too. */
function toHex(color: string): string | null {
  if (/^#[\da-f]{6}$/i.test(color)) return color;
  if (typeof document === "undefined" || !CSS.supports("color", color)) return null;
  const context = document.createElement("canvas").getContext("2d")!;
  context.fillStyle = color;
  return /^#[\da-f]{6}$/.test(context.fillStyle) ? context.fillStyle : null;
}

/** The colour that a network gives to a carrier, for a thin line on the map: dark enough, or bright enough in the dark. */
export function carrierColor(given: unknown): Rgb | null {
  const hex = typeof given === "string" ? toHex(given) : null;
  if (!hex) return null;
  let color = fromHex(hex);
  if (palette().isDark) return lifted(color);
  while (brightness(color) > 165) color = mix(color, DARK_TEXT, 0.08);
  return color;
}

/** From a pale tint of a colour, for no loading, to all of it. */
const tints = (color: Rgb) => [mix(color, palette().pale, 0.65), color];
export const shade = (color: Rgb, share: number) => between(tints(color), share);
export const shadeGradient = (color: Rgb) => gradient(tints(color));

/** The colour of the loading, or of another value, from 0 for the lowest to 1 for the highest. */
export const scaleColor = (share: number) => between(palette().loading, share);

/** The colour of a change, from -1 for the largest fall to 1 for the largest rise. */
export const scaleChange = (share: number) => between(palette().change, (share + 1) / 2);

function between(steps: Rgb[], share: number): Rgb {
  const at = Math.min(1, Math.max(0, share)) * (steps.length - 1);
  const step = Math.min(Math.floor(at), steps.length - 2);
  const next = steps[step + 1]!;
  return steps[step]!.map((from, i) => Math.round(from + (next[i]! - from) * (at - step))) as Rgb;
}

/** Without a loading, a branch has the colour of its type. */
export const branchColor = (type: Element["type"], loading: number | null | undefined): Rgb =>
  loading == null ? palette().types[type] : scaleColor(loading);

/** Whether text on it has to be dark. The accent of the dark page is too light for white. */
export const isLight = (color: Rgb) => brightness(color) > (palette().isDark ? 140 : 150);
const brightness = ([r, g, b]: Rgb) => 0.299 * r + 0.587 * g + 0.114 * b;

export const css = (color: Rgb) => `rgb(${color.join(" ")})`;
