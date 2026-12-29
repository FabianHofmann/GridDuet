import { useMemo } from "react";
import { countCarriers } from "./carriers";
import { carrierColor, type Rgb } from "./colors";
import { isOpen, useDrawnCarriers, useOpenComposites } from "./drawn";
import { CARRIER_STYLES, type Item } from "./generated";
import { useShown } from "./preview";
import type { Sketch } from "./sketch";
import { FEW, focusOf, networkOf } from "./standout";
import { useStore } from "./store";

const colorsOf = new WeakMap<Item[], Map<string, Rgb | null>>();

/** The colours of energy carriers and of technologies, as in the panel on the left. */
export function useCarrierColors(): (carrier: string) => Rgb | null {
  const items = useStore((s) => s.items);
  return useMemo(() => {
    // Each dot in a long list asks for them.
    let colors = colorsOf.get(items);
    if (!colors) {
      colors = new Map(
        items.flatMap(({ type, name, values }) => (type === "Carrier" ? [[name, carrierColor(values.color)] as const] : [])),
      );
      colorsOf.set(items, colors);
    }
    return (carrier) => colors.get(carrier) ?? null;
  }, [items]);
}

const byName = new Map<string, Rgb | null>();

/** Also of technologies without a colour in the network, as the charts have them. */
export function useTechnologyColors(): (technology: string) => Rgb | null {
  const colorOf = useCarrierColors();
  return (technology) => {
    const own = colorOf(technology);
    if (own) return own;
    if (!byName.has(technology)) {
      const found = CARRIER_STYLES.find(([pattern]) => new RegExp(pattern, "i").test(technology));
      byName.set(technology, carrierColor(found?.[1]));
    }
    return byName.get(technology)!;
  };
}

export interface Focus {
  /** The energy carriers that stand out, or null for all. */
  carriers: string[] | null;
  /** Whether branches have the colours of their energy carriers. */
  isColored: boolean;
}

/** What stands out in the drawings of the network. */
export function useFocus(withProposed = true): Focus {
  const { items } = useShown(withProposed);
  const selection = useStore((s) => s.session!.selection);
  const groups = useStore((s) => s.session!.selected_groups);
  // Whoever draws something new needs all buses.
  const isDrafting = useStore((s) => s.draft !== null);
  const drawn = useDrawnCarriers(items);
  const focus = useMemo(() => {
    const carriers = isDrafting ? null : focusOf(items, selection, groups, drawn);
    return { carriers, isColored: carriers !== null || countCarriers(items).size > FEW };
  }, [items, selection, groups, drawn, isDrafting]);
  // The selection is a new list after each message of the server, and the map takes a while.
  return useMemo(() => focus, [JSON.stringify(focus)]);
}

/** The network of the energy carriers that stand out, or null if all of it does. */
export function useFocusedNetwork({ carriers }: Focus, withProposed = true): Sketch | null {
  const { items, kinds } = useShown(withProposed);
  const open = useOpenComposites();
  return useMemo(
    () => carriers && networkOf(items, carriers, kinds, (name) => !isOpen(open, name)),
    [items, carriers, kinds, open],
  );
}
