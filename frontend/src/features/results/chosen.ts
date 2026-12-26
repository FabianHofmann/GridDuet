import { refKey } from "../../core/catalogue";
import { partsByComposite } from "../../core/composites";
import type { Item, SelectedGroup, Shown } from "../../core/generated";

export interface Chosen {
  /** What is selected and has results, or null for the whole network. */
  refs: Shown[] | null;
  /** How to call it in a sentence. */
  name: string;
}

export function nameOf(refs: Shown[]) {
  if (refs.length === 1) return refs[0]!.name;
  const composites = refs.filter(({ type }) => type === "Composite").length;
  const kind = composites === 0 ? "components" : composites === refs.length ? "composites" : "elements";
  return `${refs.length.toLocaleString()} ${kind}`;
}

/** As many items as fit in a title. */
const NAMED = 3;

function listOf(names: string[]) {
  const shown = names.length > NAMED ? names.slice(0, NAMED - 1) : names;
  const last = names.length > shown.length ? `${(names.length - shown.length).toLocaleString()} more` : shown.at(-1)!;
  const first = names.length > shown.length ? shown : shown.slice(0, -1);
  return first.length ? `${first.join(", ")} and ${last}` : last;
}

interface Picked {
  selection: Shown[];
  selected_groups: SelectedGroup[];
  selected_components: Shown[];
}

/**
 * A selection in the way that the views show its results, called by the items that were
 * picked. A composite is one element if it was picked, alone or with all of its type, or
 * if all of its parts were, one by one. Then only what it exchanges with the network counts.
 * But the members of another group, such as hydrogen, show what these do. The server does
 * the same in `selection.loose`.
 */
export function chosenOf(picked: Picked, items: Item[]): Chosen {
  const groups = picked.selected_groups.filter(({ group }) => group !== "composite");
  const labelsOf = (wanted: string) =>
    new Set(picked.selected_groups.filter(({ group }) => group === wanted).map(({ label }) => label));
  const composites = labelsOf("composite");
  const kinds = labelsOf("composite_type");
  const alone = new Set(picked.selected_components.map(refKey));
  const wholes = new Map<string, string>();
  for (const [name, parts] of partsByComposite(items)) {
    if (composites.has(name) || kinds.has(parts[0]!.composite_type!) || parts.every((part) => alone.has(refKey(part))))
      for (const part of parts) wholes.set(refKey(part), name);
  }
  const elements = (refs: Shown[]) => {
    const found = new Map<string, Shown>();
    for (const { type, name } of refs) {
      // A constraint has no results of its own.
      if (type === "GlobalConstraint") continue;
      const whole = wholes.get(refKey({ type, name }));
      const ref: Shown = whole === undefined ? { type, name } : { type: "Composite", name: whole };
      found.set(refKey(ref), ref);
    }
    return [...found.values()];
  };
  const refs = elements(picked.selection);
  if (refs.length === 0) return { refs: null, name: "Whole network" };
  const singles = [...composites].map((name): Shown => ({ type: "Composite", name }));
  const named = new Map([...singles, ...elements(picked.selected_components)].map((ref) => [refKey(ref), ref.name]));
  const names = [...groups.map(({ label }) => label || "no name"), ...named.values()];
  return { refs, name: names.length ? listOf(names) : nameOf(refs) };
}
