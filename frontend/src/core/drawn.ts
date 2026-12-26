import { useMemo } from "react";
import { create } from "zustand";
import { countCarriers, resolve, withCarriers, withThose } from "./carriers";
import { refKey } from "./catalogue";
import type { Item, Ref } from "./generated";
import { useShown } from "./preview";
import { useStore } from "./store";

/** The energy carriers that the user wants to see, in all drawings of one network. */
const useWanted = create<{ network: number | null; carriers: string[] | null }>(() => ({
  network: null,
  carriers: null,
}));

/** The energy carriers to draw, or null for all. */
export function useDrawnCarriers(items: Item[]): string[] | null {
  const network = useStore((s) => s.session!.network.id);
  const wanted = useWanted((s) => (s.network === network ? s.carriers : null));
  return useMemo(() => resolve(wanted, [...countCarriers(items).keys()]), [wanted, items]);
}

/** What the map and the schematic draw. */
export function useDrawn(withProposed = true) {
  const { items, kinds } = useShown(withProposed);
  const carriers = useDrawnCarriers(items);
  const drawn = useMemo(() => withCarriers(items, carriers, kinds), [items, carriers, kinds]);
  return { items: drawn, kinds, carriers };
}

/** Draw only these energy carriers, or all of them. */
export function drawCarriers(carriers: string[] | null) {
  const { session, items, preview } = useStore.getState();
  const known = countCarriers([...items, ...(preview?.items ?? [])]).keys();
  // Whoever wants all of them also wants those that come later.
  const isAll = !carriers?.length || [...known].every((carrier) => carriers.includes(carrier));
  useWanted.setState({ network: session!.network.id, carriers: isAll ? null : carriers });
}

/** Draw the energy carriers of these components, too, if they are not drawn yet. */
export function reveal(refs: Ref[]) {
  const { session, items } = useStore.getState();
  const { network, carriers } = useWanted.getState();
  if (!carriers || refs.length === 0 || network !== session?.network.id) return;
  const needed = withThose(items, refs, carriers);
  if (needed !== carriers) drawCarriers(needed);
}

// Whoever adds something wants to see it, also when a proposal is applied.
useStore.subscribe(({ items, itemsOf }, before) => {
  if (items === before.items || itemsOf !== before.itemsOf) return;
  if (!useWanted.getState().carriers) return;
  const old = new Set(before.items.map(refKey));
  reveal(items.filter((item) => !old.has(refKey(item))));
});
