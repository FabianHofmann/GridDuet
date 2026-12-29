import { useEffect } from "react";
import { create } from "zustand";
import { useLeft } from "./left";

const KEY = "gridduet right";

/** Whether the agent is folded to a narrow strip. That stays in this browser. */
export const useRight = create<{ isFolded: boolean }>(() => ({ isFolded: localStorage.getItem(KEY) === "folded" }));

export function foldRight(isFolded: boolean) {
  localStorage.setItem(KEY, isFolded ? "folded" : "open");
  useRight.setState({ isFolded });
}

interface Side {
  getState: () => { isFolded: boolean };
  setState: (state: { isFolded: boolean }) => void;
}

/** In windows that are narrower than this, a side leaves too little room for the main area. See also style.css. */
const SIDES: [string, Side][] = [
  ["(max-width: 979px)", useRight],
  ["(max-width: 739px)", useLeft],
];

/** Fold a side while the window is narrow. That is no choice of the user, so it is not kept. */
export function useFoldWhenNarrow() {
  useEffect(() => {
    const stop = new AbortController();
    for (const [narrow, side] of SIDES) {
      const query = window.matchMedia(narrow);
      let wasOpen = false;
      const change = () => {
        if (query.matches) {
          wasOpen = !side.getState().isFolded;
          side.setState({ isFolded: true });
        } else if (wasOpen) side.setState({ isFolded: false });
      };
      change();
      // data-agent: page
      query.addEventListener("change", change, { signal: stop.signal });
    }
    return () => stop.abort();
  }, []);
}
