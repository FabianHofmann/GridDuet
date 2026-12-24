import { CATALOGUE, TYPES } from "./catalogue";
import type { ComponentType } from "./generated";

export type Rgb = [number, number, number];

const fromHex = (hex: string) =>
  [1, 3, 5].map((at) => Number.parseInt(hex.slice(at, at + 2), 16)) as Rgb;

export const ACCENT: Rgb = [209, 52, 110];
const NEUTRAL: Rgb = [100, 116, 139];
export const TYPE_COLORS = Object.fromEntries(
  TYPES.map((type) => [type, fromHex(CATALOGUE[type].color)]),
) as Record<ComponentType, Rgb>;
const LOW: Rgb = [182, 213, 248];
const HIGH: Rgb = [14, 61, 126];

export function loadingColor(loading: number | null | undefined): Rgb {
  if (loading == null) return NEUTRAL;
  const share = Math.min(1, Math.max(0, loading));
  return LOW.map((low, i) => Math.round(low + (HIGH[i]! - low) * share)) as Rgb;
}

export const css = (color: Rgb) => `rgb(${color.join(" ")})`;
