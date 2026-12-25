import { useMemo } from "react";
import { create } from "zustand";
import { carrierOf, countCarriers, resolve, withCarriers } from "./carriers";
import type { Item, Ref } from "./generated";
import { busesOf } from "./look";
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
export const drawCarriers = (carriers: string[] | null) =>
  useWanted.setState({
    network: useStore.getState().session!.network.id,
    carriers: carriers?.length ? carriers : null,
  });

/** Draw the energy carriers of these components, too. */
export function reveal(refs: Ref[]) {
  const { session, items } = useStore.getState();
  const { network, carriers } = useWanted.getState();
  if (!carriers || network !== session!.network.id) return;
  const buses = new Set(busesOf(items, refs));
  const theirs = items.filter((i) => i.type === "Bus" && buses.has(i.name)).map(carrierOf);
  drawCarriers([...new Set([...carriers, ...theirs])]);
}
