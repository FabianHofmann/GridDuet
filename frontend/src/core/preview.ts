import { useMemo } from "react";
import type { Change, Item, Preview, Ref } from "./generated";
import { useStore } from "./store";

export type Kind = Change["kind"];
/** Tells the kinds apart without their colours. */
export const SIGNS: Record<Kind, string> = { added: "+", changed: "~", removed: "−" };
export type Kinds = Map<string, Kind>;

export const refKey = ({ type, name }: Ref) => `${type}/${name}`;

/**
 * The network as the agent proposes it. Removed components stay, so that the views can
 * mark them.
 */
export function withProposal(items: Item[], preview: Preview | null) {
  const kinds: Kinds = new Map(preview?.changes.map((change) => [refKey(change), change.kind]));
  if (!preview || kinds.size === 0) return { items, kinds };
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
