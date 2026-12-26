import type { Analysis } from "../../../core/generated";
import type { Entry } from "./parts";

type Part = Omit<Analysis["parts"][number], "label"> & { label: string };

/** Whether supply and withdrawal are apart, as in an energy balance. */
export const hasSides = (parts: Pick<Part, "side">[]) => parts.some(({ side }) => side !== null);

/** A part with its side, because the same one can be on both. */
export const nameOf = ({ label, side }: Pick<Part, "label" | "side">) => (side ? `${label}, ${side}` : label);

/** Tells the two sides of a part apart. */
export const idOf = ({ key, side }: Pick<Part, "key" | "side">) => `${side ?? ""}/${key}`;

/** One line for each part, with both of its sides. */
export function entriesOf<T extends Part>(parts: T[], text: (part: T, index: number) => string): Entry[] {
  const found = new Map<string, Entry>();
  const isSided = hasSides(parts);
  parts.forEach((part, i) => {
    const { key, label, color, side } = part;
    const entry = found.get(key) ?? { key, label, color, value: "", ...(isSided ? { withdrawn: "" } : {}) };
    entry[side === "withdrawal" ? "withdrawn" : "value"] = text(part, i);
    found.set(key, entry);
  });
  return [...found.values()];
}
