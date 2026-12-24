import type { ComponentType } from "./types";

type Rgb = [number, number, number];

export const ACCENT: Rgb = [209, 52, 110];
export const NEUTRAL: Rgb = [100, 116, 139];
export const TYPE_COLORS: Record<ComponentType, Rgb> = {
  Bus: [31, 41, 55],
  Line: NEUTRAL,
  Generator: [37, 125, 224],
  Load: [244, 114, 48],
  Store: [0, 184, 148],
};
const LOW: Rgb = [182, 213, 248];
const HIGH: Rgb = [14, 61, 126];

export function loadingColor(loading: number | null | undefined): Rgb {
  if (loading == null) return NEUTRAL;
  const share = Math.min(1, Math.max(0, loading));
  return LOW.map((low, i) => Math.round(low + (HIGH[i]! - low) * share)) as Rgb;
}

export const css = (color: Rgb) => `rgb(${color.join(" ")})`;
