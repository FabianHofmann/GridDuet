import { useLayoutEffect, useMemo, useState, type RefObject } from "react";

type Side = "top" | "right" | "bottom" | "left";
type Room = Record<Side, `${number}px`>;

const EDGE = 24;
const GAP = 14;
/** Of the height. In a low drawing, something has to be left to draw on. */
const MOST = 0.45;

/**
 * How much room a drawing leaves at its edges for what floats over it, such as buttons,
 * which can take several rows. Whatever floats there is marked with `data-floats`.
 */
export function useRoom(canvas: RefObject<HTMLElement | null>): Room {
  const [{ top, bottom }, setRoom] = useState({ top: EDGE, bottom: EDGE });
  useLayoutEffect(() => {
    const drawing = canvas.current?.closest<HTMLElement>(".drawing");
    if (!drawing) return;
    const measure = () => {
      const all = drawing.getBoundingClientRect();
      const most = Math.round(all.height * MOST);
      const found = { top: EDGE, bottom: EDGE };
      for (const element of drawing.querySelectorAll("[data-floats]")) {
        const box = element.getBoundingClientRect();
        if (box.height === 0) continue;
        const isAbove = box.top - all.top < all.bottom - box.bottom;
        const needed = Math.ceil(isAbove ? box.bottom - all.top : all.bottom - box.top) + GAP;
        const side = isAbove ? "top" : "bottom";
        found[side] = Math.max(found[side], Math.min(most, needed));
      }
      setRoom((old) => (old.top === found.top && old.bottom === found.bottom ? old : found));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(drawing);
    for (const element of drawing.querySelectorAll("[data-floats]")) observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return useMemo(
    () => ({ top: `${top}px`, right: `${EDGE}px`, bottom: `${bottom}px`, left: `${EDGE}px` }),
    [top, bottom],
  );
}
