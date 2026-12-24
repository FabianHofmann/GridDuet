import { useEffect, useRef } from "react";
import { create } from "zustand";
import type { Opened, PanelName } from "./generated";
import { showMoment } from "./moment";
import { useStore } from "./store";

/** The panel that something asked for last. The count makes a second request count too. */
export const useOpened = create<{
  panel: string | null;
  count: number;
  request: Opened | null;
}>(() => ({ panel: null, count: 0, request: null }));

/** Bring a panel to the front, from anywhere, by its id. */
export const openPanel = (panel: string) =>
  useOpened.setState(({ count }) => ({ panel, count: count + 1 }));

/** Call a function when one of these panels should open. */
export function useOpenRequest(isMine: (panel: string) => boolean, open: (panel: string) => void) {
  const panel = useOpened((s) => s.panel);
  const count = useOpened((s) => s.count);
  const handled = useRef(0);
  useEffect(() => {
    if (count === handled.current) return;
    handled.current = count;
    if (panel && isMine(panel)) open(panel);
  }, [count]);
}

/** Follow the agent when it opens something, but not to what it opened before this page. */
export function useOpenedByAgent() {
  const opened = useStore((s) => s.session?.opened);
  const connected = useStore((s) => s.session !== null);
  const known = useRef<number | null | undefined>(undefined);
  useEffect(() => {
    if (!connected) {
      known.current = undefined;
      return;
    }
    const isNew = known.current !== undefined && opened && opened.id !== known.current;
    known.current = opened?.id ?? null;
    if (!isNew) return;
    // The panel may disappear. Leaving a cell saves what the user has typed in it.
    const { activeElement } = document;
    if (activeElement instanceof HTMLElement && activeElement.closest("main")) activeElement.blur();
    useOpened.setState({ request: opened });
    openPanel(opened.panel);
    if (useStore.getState().session?.results) void showMoment(opened.snapshot);
  }, [connected, opened?.id]);
}

/** Hand a panel what the agent wants to see in it, such as a type or a bus. Only once. */
export function useRequest(panel: PanelName, handle: (request: Opened) => void) {
  const request = useOpened((s) => s.request);
  useEffect(() => {
    if (request?.panel !== panel) return;
    useOpened.setState({ request: null });
    handle(request);
  }, [request]);
}
