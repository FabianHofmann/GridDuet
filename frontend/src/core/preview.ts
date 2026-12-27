import { useMemo } from "react";
import { refKey } from "./catalogue";
import type { Change, Item, Preview, Ref } from "./generated";
import { useStore } from "./store";

export { refKey };
export type Kind = Change["kind"];
/** Tells the kinds apart without their colours. */
export const SIGNS: Record<Kind, string> = { added: "+", changed: "~", removed: "−" };
export type Kinds = Map<string, Kind>;

/** Always the same one, so that nothing seems to have changed without a proposal. */
const NONE: Kinds = new Map();

/**
 * The network as the agent proposes it. Removed components stay, so that the views can
 * mark them.
 */
export function withProposal(items: Item[], preview: Preview | null) {
  if (!preview?.changes.length) return { items, kinds: NONE };
  const kinds: Kinds = new Map(preview.changes.map((change) => [refKey(change), change.kind]));
  const proposed = new Map(preview.items.map((item) => [refKey(item), item]));
  const added = preview.items.filter((item) => kinds.get(refKey(item)) === "added");
  return { items: [...items.map((item) => proposed.get(refKey(item)) ?? item), ...added], kinds };
}

/** What the map and the schematic draw. The results know nothing of a proposal. */
export function useShown(withProposed = true) {
  const items = useStore((s) => s.items);
  const preview = useStore((s) => (withProposed ? s.preview : null));
  return useMemo(() => withProposal(items, preview), [items, preview]);
}

/** A component that exists only in the proposal cannot be selected. */
export const isOnlyProposed = (ref: Ref) =>
  useStore
    .getState()
    .preview?.changes.some((c) => c.kind === "added" && refKey(c) === refKey(ref)) ?? false;
