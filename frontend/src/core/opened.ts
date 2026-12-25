import { useEffect, useRef } from "react";
import { create } from "zustand";
import { useArea } from "./area";
import type { Actions, OpenPanelArgs, PanelName, ViewRequest } from "./generated";
import { useStore } from "./store";

/** The actions of the agent that change only what the views show. */
type ViewAction = {
  [N in keyof Actions]: Actions[N]["result"] extends ViewRequest ? N : never;
}[keyof Actions];
type Requests = { [N in ViewAction]?: Actions[N]["arguments"] };

/** Panels that these open by themselves. */
const PANEL_OF: Partial<Record<ViewAction, PanelName>> = {
  show_table: "table",
  show_dispatch: "dispatch",
  show_statistics: "statistics",
};

interface Opening {
  panel: string;
  size?: OpenPanelArgs["size"];
}

export const useOpened = create<{
  /** Every panel that something asked for, the last one at the end. */
  openings: Opening[];
  /** What the agent wants to see in the views, until one of them takes it. */
  requests: Requests;
}>(() => ({ openings: [], requests: {} }));

/** Bring a panel to the front, from anywhere, by its id. */
export const openPanel = (panel: string, size?: Opening["size"]) =>
  useOpened.setState(({ openings }) => ({ openings: [...openings, { panel, size }] }));

/** Call a function when one of these panels should open. */
export function useOpenRequest(
  isMine: (panel: string) => boolean,
  open: (panel: string, size: Opening["size"]) => void,
) {
  const openings = useOpened((s) => s.openings);
  const handled = useRef(openings.length);
  useEffect(() => {
    const news = openings.slice(handled.current);
    handled.current = openings.length;
    for (const { panel, size } of news) if (isMine(panel)) open(panel, size);
  }, [openings]);
}

/** Follow the agent in what it shows, but not in what it showed before this page. */
export function useFollowAgent() {
  const requests = useStore((s) => s.session?.view_requests);
  const connected = requests !== undefined;
  const last = requests?.at(-1)?.id ?? 0;
  const known = useRef<number | null>(null);
  useEffect(() => {
    const before = known.current;
    known.current = connected ? last : null;
    if (!requests || before === null) return;
    const news = requests.filter(({ id }) => id > before);
    if (news.length === 0) return;
    // The panel may disappear. Leaving a cell saves what the user has typed in it.
    const { activeElement } = document;
    if (activeElement instanceof HTMLElement && activeElement.closest("main")) activeElement.blur();
    news.forEach(follow);
  }, [connected, last]);
}

function follow({ action, arguments: given }: ViewRequest) {
  const name = action as ViewAction;
  if (name === "open_panel") {
    const { panel, size } = given as unknown as OpenPanelArgs;
    // Only the overview has something to choose.
    if (panel === "overview") ask(name, given);
    return openPanel(panel, size);
  }
  if (name === "show_dispatch" && given.drawing) useArea.setState({ drawing: String(given.drawing) });
  ask(name, given);
  const panel = PANEL_OF[name];
  if (panel) openPanel(panel);
}

const ask = (name: ViewAction, given: ViewRequest["arguments"]) =>
  useOpened.setState(({ requests }) => ({ requests: { ...requests, [name]: given } }));

/**
 * Do what the agent asks a view for. Only the first view that accepts it gets it, also if
 * it opens later.
 */
export function useRequest<N extends ViewAction>(
  name: N,
  handle: (request: Actions[N]["arguments"]) => void,
  accepts: (request: Actions[N]["arguments"]) => boolean = () => true,
) {
  const request = useOpened((s) => s.requests[name]) as Actions[N]["arguments"] | undefined;
  useEffect(() => {
    if (!request || useOpened.getState().requests[name] !== request || !accepts(request)) return;
    useOpened.setState(({ requests }) => ({ requests: { ...requests, [name]: undefined } }));
    handle(request);
  }, [request]);
}
