import { TECHNOLOGIES } from "./generated";

type Technology = (typeof TECHNOLOGIES)[number];

const PATTERNS = TECHNOLOGIES.map(({ words }) => new RegExp(words, "i"));

/** What the name of a carrier says about it, or null. The server does the same in `technology.py`. */
export function find<K extends "color" | "picture" | "emits">(name: string, what: K): Exclude<Technology[K], null> | null {
  const found = TECHNOLOGIES.find((each, i) => each[what] !== null && PATTERNS[i]!.test(name));
  return (found?.[what] ?? null) as Exclude<Technology[K], null> | null;
}

/** t of CO2 per MWh that a fuel with this name usually emits, or null if it says nothing, or that it is none. */
export const typicalFactor = (name: string): number | null => find(name, "emits") || null;
