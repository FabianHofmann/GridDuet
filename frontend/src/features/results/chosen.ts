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

/**
 * A selection in the way that the views show its results. With all of its parts, a
 * composite is one element, and only what it exchanges with the network counts. But all
 * members of another group, such as hydrogen, show what these do. The server does the
 * same for the agent in `with_composites`.
 */
export function chosenOf(
  { selection, selected_group: group }: { selection: Shown[]; selected_group: SelectedGroup | null },
  items: Item[],
): Chosen {
  const selected = new Set(selection.map(refKey));
  const wholes = new Map<string, string>();
  if (!group || group.group === "composite") {
    for (const [name, parts] of partsByComposite(items)) {
      if (parts.every((part) => selected.has(refKey(part))))
        for (const part of parts) wholes.set(refKey(part), name);
    }
  }
  const refs = new Map<string, Shown>();
  for (const { type, name } of selection) {
    // A constraint has no results of its own.
    if (type === "GlobalConstraint") continue;
    const whole = wholes.get(refKey({ type, name }));
    const ref: Shown = whole === undefined ? { type, name } : { type: "Composite", name: whole };
    refs.set(refKey(ref), ref);
  }
  const all = [...refs.values()];
  if (all.length === 0) return { refs: null, name: "Whole network" };
  return { refs: all, name: group && all.length > 1 ? group.label || nameOf(all) : nameOf(all) };
}
