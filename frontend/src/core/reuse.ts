import { useRef } from "react";

const isPlain = (value: object) => Object.getPrototypeOf(value) === Object.prototype;

/** Whether two values say the same. Maps, sets and functions do only if they are the same object. */
export function isSame(a: unknown, b: unknown): boolean {
  if (Object.is(a, b)) return true;
  if (typeof a !== "object" || typeof b !== "object" || a === null || b === null) return false;
  if (Array.isArray(a))
    return Array.isArray(b) && a.length === b.length && a.every((value, index) => isSame(value, b[index]));
  if (!isPlain(a) || !isPlain(b)) return false;
  const [one, other] = [a as Record<string, unknown>, b as Record<string, unknown>];
  const keys = Object.keys(one);
  return keys.length === Object.keys(other).length && keys.every((key) => key in other && isSame(one[key], other[key]));
}

/**
 * The new list, with the old objects wherever they say the same, or the old list if nothing
 * is new. React and the drawings skip an object that they know, so an edit of one component
 * in a network of thousands draws only this one again.
 */
export function reuse<T extends object>(before: T[], now: T[], keyOf: (one: T) => string): T[] {
  if (before.length === 0 || before === now) return now;
  const known = new Map(before.map((one) => [keyOf(one), one]));
  const found = now.map((one) => {
    const old = known.get(keyOf(one));
    return old !== undefined && isSame(old, one) ? old : one;
  });
  const isUnchanged = found.length === before.length && found.every((one, index) => one === before[index]);
  return isUnchanged ? before : found;
}

/** Do the same between one drawing of a part of the page and the next. */
export function useReused<T extends object>(now: T[], keyOf: (one: T) => string): T[] {
  const last = useRef(now);
  last.current = reuse(last.current, now, keyOf);
  return last.current;
}
