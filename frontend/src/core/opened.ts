import { useEffect, useRef } from "react";
import { create } from "zustand";
import { chooseDrawing } from "./area";
import { partsByComposite } from "./composites";
import { drawChanges } from "./changes";
import { openFigure, useFigures } from "./figures";
import { drawCarriers, openAround, openComposites, reveal } from "./drawn";
import { INPUT_METRICS, type Actions, type LookAtArgs, type OpenPanelArgs, type PanelName, type PlaceInSchematicArgs, type PlayResultsArgs, type Ref, type ShowChangesArgs, type SetThemeArgs, type ShowReportBlockArgs, type ShowShapesArgs, type Shown, type ViewRequest } from "./generated";
import { drawShapes, isOfResults } from "./shapes";
import { widenLeft } from "./left";
import { moveFlows } from "./motion";
import { setSplit } from "./split";
import { inputsVersion, showError, useStore } from "./store";
import { setTheme } from "./theme";

/** The actions of the agent that change only what the views show. */
type ViewAction = {
  [N in keyof Actions]: ViewRequest extends Actions[N]["result"] ? N : never;
}[keyof Actions];
type Requests = { [N in ViewAction]?: Actions[N]["arguments"][] };

/** Panels that these open by themselves. */
const PANEL_OF: Partial<Record<ViewAction, PanelName>> = {
  show_table: "components",
  show_overview: "overview",
  show_statistics: "statistics",
  show_optimization: "optimization",
  export_report: "report",
  show_report_block: "report",
};

/** Each request of these counts. Of the others, only the last one does. */
const ADDS_UP = new Set<ViewAction>(["look_at", "place_in_schematic", "set_voice", "show_statistics"]);

interface Opening {
  panel: string;
  size?: OpenPanelArgs["size"];
}

export const useOpened = create<{
  /** Every panel that something asked for, the last one at the end. */
  openings: Opening[];
  /** What the agent wants to see in the views, until one of them takes it. */
  requests: Requests;
  /** The panel that the user has opened with keys, until the cursor is there. */
  focus: { panel: string } | null;
}>(() => ({ openings: [], requests: {}, focus: null }));

/** Bring a panel to the front, from anywhere, by its id. */
export const openPanel = (panel: string, size?: Opening["size"]) =>
  useOpened.setState(({ openings }) => ({ openings: [...openings, { panel, size }], focus: null }));

/** Open a panel for a user with a keyboard: the cursor goes there, too. */
export function goTo(panel: string) {
  openPanel(panel);
  // A new object, because the same keys may be pressed again.
  const focus = { panel };
  useOpened.setState({ focus });
  // Whatever could not be loaded until then must not take the cursor away later.
  setTimeout(() => useOpened.getState().focus === focus && useOpened.setState({ focus: null }), 3000);
}

/**
 * Put the cursor into a panel that `goTo` has opened, once `ready`. What `focus` returns says
 * if that is done. If not, the tab of the panel gets it.
 */
export function useFocusRequest(panel: string | undefined, focus: () => boolean, ready = true) {
  const wanted = useOpened((s) => s.focus);
  useEffect(() => {
    // Another part of the page may have done it a moment ago.
    if (!ready || panel === undefined || useOpened.getState().focus?.panel !== panel) return;
    if (focus()) useOpened.setState({ focus: null });
  }, [wanted, panel, ready]);
}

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
  const last = requests?.at(-1)?.id ?? 0;
  /** What it asks for may be about a component that the page is still loading. */
  const isLoaded = useStore((s) => s.session !== null && s.itemsVersion === inputsVersion(s.session));
  const known = useRef<number | null>(null);
  useEffect(() => {
    // It stays while the connection is lost, to catch up afterwards.
    if (!requests) return;
    const before = known.current;
    // A smaller number comes from a server that has started again.
    const isStart = before === null || last < before;
    if (!isStart && !isLoaded) return;
    known.current = last;
    if (isStart) return;
    requests.filter(({ id }) => id > before).forEach(follow);
  }, [requests !== undefined, last, isLoaded]);
}

/** Leave a field in the main area before it disappears. That saves what is typed in it. */
export function leaveField() {
  const { activeElement } = document;
  if (activeElement instanceof HTMLElement && activeElement.closest("main")) activeElement.blur();
}

/** The components themselves, and the parts of the composites among them. */
function partsOf(shown: Shown[]): Ref[] {
  const { items, preview } = useStore.getState();
  const parts = partsByComposite(items);
  const proposed = partsByComposite(preview?.items ?? []);
  return shown.flatMap(({ type, name }) =>
    type === "Composite" ? (parts.get(name) ?? proposed.get(name) ?? []) : [{ type, name }],
  );
}

/** Move and zoom the drawing to these, or to the whole network, as `look_at` of the agent does. */
export const lookAt = (components: Shown[]) => follow({ action: "look_at", arguments: { components } });

function follow({ action, arguments: asked }: Omit<ViewRequest, "id">) {
  let given = asked;
  const name = action as ViewAction;
  if (name === "open_panel") {
    const { panel, size, drawing_share, left_width } = given as unknown as OpenPanelArgs;
    if (drawing_share != null) setSplit(drawing_share === "usual" ? null : drawing_share);
    if (left_width != null) widenLeft(left_width === "usual" ? null : left_width);
    return openPanel(panel, size);
  }
  if (name === "set_theme") return setTheme((given as unknown as SetThemeArgs).theme);
  if (name === "play_results") {
    // The arrows alone are no reason to leave another panel.
    const { playing, moving_arrows } = given as unknown as PlayResultsArgs;
    if (moving_arrows != null) moveFlows(moving_arrows);
    if (playing == null) return;
  }
  if (name === "show_overview" && given.drawing) chooseDrawing(String(given.drawing));
  // Before the view takes the request, so that it finds what it has to show.
  if (name === "look_at") {
    const { carriers, open_composites, components } = given as unknown as LookAtArgs;
    if (carriers) drawCarriers(carriers);
    if (open_composites) openComposites(open_composites);
    const parts = partsOf(components ?? []);
    openAround(partsOf((components ?? []).filter(({ type }) => type !== "Composite")));
    reveal(parts);
    given = { ...given, components: parts };
  }
  if (name === "place_in_schematic") {
    const { bus, beside } = given as unknown as PlaceInSchematicArgs;
    const buses = [bus, beside].map((name) => ({ type: "Bus" as const, name }));
    openAround(buses);
    reveal(buses);
  }
  if (name === "show_shapes") {
    const { layers, colors } = given as unknown as ShowShapesArgs;
    drawShapes({ layers, colors });
    if (colors && isOfResults(colors)) openPanel("overview");
  }
  if (name === "show_changes") {
    const { before, after, draw } = given as unknown as ShowChangesArgs;
    if (!draw || !before || !after) return drawChanges(null);
    drawChanges({ before, after });
    return openPanel("overview");
  }
  if (name === "show_report_block") {
    const { id, in_analyze, note } = given as unknown as ShowReportBlockArgs & { note?: string };
    // The views that show it have a request of their own.
    if (in_analyze) return openFigure({ network: useStore.getState().session!.network.id, id, note: note ?? "" });
  }
  if (name === "show_statistics") {
    // Of an open figure this is another version, also before the view has shown it.
    const { open } = useFigures.getState();
    if (open) openFigure({ ...open, isChanged: true });
  }
  ask(name, given);
  const isOfInputs = name === "show_statistics" && INPUT_METRICS.includes(String(given.metric));
  const panel = isOfInputs ? "input_statistics" : PANEL_OF[name];
  if (panel) openPanel(panel);
}

const ask = (name: ViewAction, given: ViewRequest["arguments"]) =>
  useOpened.setState(({ requests }) => ({
    requests: { ...requests, [name]: [...(requests[name] ?? []), given] },
  }));

/** How a view takes requests. */
interface Taking<N extends ViewAction> {
  /** Leaves a request to another view, and all after it. */
  accepts?: (request: Actions[N]["arguments"]) => boolean;
  /** Takes its requests also from behind those of another view, which may never open. */
  isApart?: boolean;
  /** Requests wait while this is false. */
  ready?: boolean;
}

/**
 * Do what the agent asks a view for, one request after the other. Only the first view that
 * accepts a request gets it, also if it opens later.
 */
export function useRequest<N extends ViewAction>(
  name: N,
  handle: (request: Actions[N]["arguments"]) => unknown,
  { accepts = () => true, isApart = false, ready = true }: Taking<N> = {},
) {
  const queue = useOpened((s) => s.requests[name]);
  const running = useRef<Promise<unknown>>(Promise.resolve());
  useEffect(() => {
    const waiting = (useOpened.getState().requests[name] ?? []) as Actions[N]["arguments"][];
    if (!ready || waiting.length === 0) return;
    const end = waiting.findIndex((request) => !accepts(request));
    const mine = isApart ? waiting.filter(accepts) : end < 0 ? waiting : waiting.slice(0, end);
    if (mine.length === 0) return;
    const left = waiting.filter((request) => !mine.includes(request));
    useOpened.setState(({ requests }) => ({ requests: { ...requests, [name]: left } }));
    for (const request of ADDS_UP.has(name) ? mine : mine.slice(-1))
      running.current = running.current.then(() => handle(request)).catch(showError);
  }, [queue, ready]);
}
