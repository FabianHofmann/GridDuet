import { useMemo } from "react";
import { create } from "zustand";
import { countCarriers, resolve, withThose } from "./carriers";
import { refKey } from "./catalogue";
import { busesAround, partsByComposite } from "./composites";
import type { Item, Ref } from "./generated";
import { useShown } from "./preview";
import { sketch } from "./sketch";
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

/**
 * The composites that all drawings of one network show with their parts. The others are
 * one element each, also those that come later.
 */
const useOpen = create<{ network: number | null; composites: string[] | "all" }>(() => ({
  network: null,
  composites: [],
}));
const NONE: string[] = [];

export function useOpenComposites(): string[] | "all" {
  const network = useStore((s) => s.session!.network.id);
  return useOpen((s) => (s.network === network ? s.composites : NONE));
}

export const isOpen = (open: string[] | "all", composite: string) =>
  open === "all" || open.includes(composite);

/** Draw these composites with their parts, and all others as one element each. */
export const openComposites = (composites: string[] | "all") =>
  useOpen.setState({ network: useStore.getState().session!.network.id, composites });

function currentlyOpen() {
  const { network, composites } = useOpen.getState();
  return network === useStore.getState().session?.network.id ? composites : NONE;
}

/** Open or fold one composite. */
export function openComposite(name: string, open: boolean) {
  const { items, preview } = useStore.getState();
  const now = currentlyOpen();
  if (isOpen(now, name) === open) return;
  const known = partsByComposite([...items, ...(preview?.items ?? [])]).keys();
  const all = now === "all" ? [...known] : now;
  openComposites(open ? [...all, name] : all.filter((other) => other !== name));
}

/** What the map and the schematic draw. */
export function useDrawn(withProposed = true) {
  const { items, kinds } = useShown(withProposed);
  const carriers = useDrawnCarriers(items);
  const open = useOpenComposites();
  const drawing = useMemo(
    () => sketch(items, carriers, kinds, (name) => !isOpen(open, name)),
    [items, carriers, kinds, open],
  );
  return { drawing, kinds, carriers, open };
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
  // A folded composite needs only what it is connected to.
  const open = currentlyOpen();
  const parts = partsByComposite(items);
  const composites = new Map(items.map((item) => [refKey(item), item.composite]));
  const wanted = refs.flatMap((ref): Ref[] => {
    const name = composites.get(refKey(ref));
    const around = name === undefined || isOpen(open, name) ? NONE : busesAround(parts.get(name)!);
    return around.length ? around.slice(0, 2).map((bus) => ({ type: "Bus", name: bus })) : [ref];
  });
  const needed = withThose(items, wanted, carriers);
  if (needed !== carriers) drawCarriers(needed);
}

/** Open the composites that these are parts of, to show them. */
export function openAround(refs: Ref[]) {
  const wanted = new Set(refs.map(refKey));
  const { items, preview } = useStore.getState();
  for (const item of [...items, ...(preview?.items ?? [])])
    if (item.composite !== undefined && wanted.has(refKey(item))) openComposite(item.composite, true);
}

// Whoever adds something wants to see it, also when a proposal is applied.
useStore.subscribe(({ items, itemsOf }, before) => {
  if (items === before.items || itemsOf !== before.itemsOf) return;
  if (!useWanted.getState().carriers) return;
  const old = new Set(before.items.map(refKey));
  reveal(items.filter((item) => !old.has(refKey(item))));
});
