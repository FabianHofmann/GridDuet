import { useEffect } from "react";
import { flushSync } from "react-dom";
import { create } from "zustand";
import { isLeftFolded, LEFT_IS_NARROW, useLeft } from "./left";

const KEY = "gridduet right";
const isRightFolded = () => localStorage.getItem(KEY) === "folded";
/** In windows that are narrower than this, the agent leaves too little room. See also style.css. */
const RIGHT_IS_NARROW = window.matchMedia("(max-width: 979px)");

/** Whether the agent is folded to a narrow strip. That stays in this browser. */
export const useRight = create<{ isFolded: boolean }>(() => ({ isFolded: isRightFolded() }));

export function foldRight(isFolded: boolean) {
  // What one does in a narrow window says nothing about a wide one.
  if (!RIGHT_IS_NARROW.matches) localStorage.setItem(KEY, isFolded ? "folded" : "open");
  useRight.setState({ isFolded });
}

const SIDES = [
  { narrow: RIGHT_IS_NARROW, side: useRight, isFolded: isRightFolded, area: ".app > .right" },
  { narrow: LEFT_IS_NARROW, side: useLeft, isFolded: isLeftFolded, area: ".app > .left" },
];

/** Fold a side while the window is narrow. That is no choice of the user, so it is not kept. */
export function useFoldWhenNarrow() {
  useEffect(() => {
    const stop = new AbortController();
    for (const { narrow, side, isFolded, area } of SIDES) {
      const change = () => {
        const panel = document.querySelector(area);
        const hadCursor = panel?.contains(document.activeElement);
        flushSync(() => side.setState({ isFolded: narrow.matches || isFolded() }));
        if (hadCursor && narrow.matches) panel!.querySelector<HTMLElement>("[data-agent='open_panel.size']")?.focus();
      };
      if (narrow.matches) side.setState({ isFolded: true });
      // data-agent: page
      narrow.addEventListener("change", change, { signal: stop.signal });
    }
    return () => stop.abort();
  }, []);
}
