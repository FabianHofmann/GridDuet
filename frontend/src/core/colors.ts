import { CATALOGUE, TYPES } from "./catalogue";
import type { ComponentType } from "./generated";

export type Rgb = [number, number, number];

const fromHex = (hex: string) =>
  [1, 3, 5].map((at) => Number.parseInt(hex.slice(at, at + 2), 16)) as Rgb;

export const ACCENT: Rgb = fromHex("#c2491d");
const NEUTRAL: Rgb = fromHex("#a39689");
export const TYPE_COLORS = Object.fromEntries(
  TYPES.map((type) => [type, fromHex(CATALOGUE[type].color)]),
) as Record<ComponentType, Rgb>;
const LOW: Rgb = fromHex("#e3a567");
const HIGH: Rgb = fromHex("#7d2a12");

export function loadingColor(loading: number | null | undefined): Rgb {
  if (loading == null) return NEUTRAL;
  const share = Math.min(1, Math.max(0, loading));
  return LOW.map((low, i) => Math.round(low + (HIGH[i]! - low) * share)) as Rgb;
}

export const css = (color: Rgb) => `rgb(${color.join(" ")})`;
