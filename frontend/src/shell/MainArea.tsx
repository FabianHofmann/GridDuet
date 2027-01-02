import { useEffect, useRef, type CSSProperties } from "react";
import { chooseDrawing, setUsualDrawing, useArea } from "../core/area";
import { useCommands, type Command } from "../core/commands";
import { NEW_COMPONENT } from "../core/draft";
import { useFigures } from "../core/figures";
import { setFresh, useFresh } from "../core/fresh";
import { withKeys } from "../core/keys";
import { goTo, leaveField, lookAt, openPanel, useOpened, useOpenRequest, useRequest } from "../core/opened";
import type { Group, Panel } from "../core/panels";
import { isOffTheMap } from "../core/places";
import { isOfResults } from "../core/shapes";
import { useSplit } from "../core/split";
import { useResultsReady, useStore } from "../core/store";
import { useTold } from "../core/view";
import { CarrierChoice } from "./CarrierChoice";
import { CompositeChoice } from "./CompositeChoice";
import { ScopeLine } from "./ScopeLine";
import { ShapeChoice } from "./ShapeChoice";
import { Splitter } from "./Splitter";
import { panelsIn } from "./features";
import { Show, Slot, useTabFocus } from "./Slot";

const PANELS = panelsIn("main");
const DRAWINGS = PANELS.filter((panel) => panel.isDrawing);
const GROUPS: Record<Group, string> = { prepare: "Prepare", analyze: "Analyze", report: "Report" };
const panelsOf = (group: Group) => PANELS.filter((panel) => panel.group === group);
/** The drawings share one tab, and a switch in the view chooses between them. */
const tabsOf = (group: Group) =>
  panelsOf(group).filter((panel) => !panel.isDrawing || panel === DRAWINGS[0]);
/** An area with one panel needs no tabs for it. */
const isAlone = (group: Group) => tabsOf(group).length === 1;
/** The tabs have the numbers 1 to 9 as keys, in the order in which they stand there. */
const NUMBERED = (Object.keys(GROUPS) as Group[]).flatMap(tabsOf).filter(({ hasNoNumber }) => !hasNoNumber).slice(0, 9);
const keysOf = (panel: Panel) => {
  const index = NUMBERED.indexOf(panel);
  return index < 0 ? undefined : `Mod+${index + 1}`;
};
const titleOf = (panel: Panel) => (panel.isDrawing ? "Overview" : panel.title);
const find = (id: string | null | undefined) => PANELS.find((panel) => panel.id === id);

/**
 * The first drawing is the default, except for a network without coordinates. That is decided
 * when a network has its first buses, so that the drawing does not change while one edits it.
 */
const usual = new Map<number, string | null>();
const DEFAULT = DRAWINGS[0]?.id ?? null;
// Other features ask for it before any panel was opened.
setUsualDrawing(DEFAULT);
useStore.subscribe(({ items, itemsOf, preview }, before) => {
  if (itemsOf === null || (items === before.items && preview === before.preview)) return;
  const hasBuses = items.some(({ type }) => type === "Bus");
  if (!hasBuses) usual.delete(itemsOf);
  if (!usual.has(itemsOf)) {
    // What the agent proposes for an empty network has to be seen, too.
    const shown = hasBuses ? items : [...items, ...(preview?.items ?? [])];
    const fits = DRAWINGS.find((panel) => !panel.needsCoordinates || !isOffTheMap(shown));
    if (!hasBuses) return setUsualDrawing(fits?.id ?? DEFAULT);
    usual.set(itemsOf, fits?.id ?? DEFAULT);
  }
  setUsualDrawing(usual.get(itemsOf) ?? DEFAULT);
});

function show(panel: Panel) {
  const group = panel.group!;
  const { group: before, open } = useArea.getState();
  if (before !== group || open[group] !== panel.id) leaveField();
  useArea.setState(({ open }) => ({ group, open: { ...open, [group]: panel.id } }));
  if (panel.isDrawing) chooseDrawing(panel.id);
}

/** Whether the open view shows the network, so that it can move to something. */
export function isNetworkDrawn() {
  const { group, open } = useArea.getState();
  const chosen = find(open[group]) ?? panelsOf(group)[0];
  if (group !== "prepare" && !useStore.getState().results && !chosen?.worksWithoutResults) return false;
  return Boolean(chosen?.isDrawing || chosen?.hasDrawing);
}

const tabCommands = (drawing: Panel | undefined): Command[] =>
  (Object.keys(GROUPS) as Group[]).flatMap((group) =>
    tabsOf(group).map((panel) => {
      const keys = keysOf(panel);
      return {
        title: isAlone(group) ? GROUPS[group] : `${GROUPS[group]}: ${titleOf(panel)}`,
        section: "Go to",
        words: "open show view tab",
        ...(keys && { keys: [keys] }),
        run: () => goTo((panel.isDrawing && drawing ? drawing : panel).id),
      };
    }),
  );

export function MainArea() {
  const area = useArea();
  const { group } = area;
  const results = useStore((s) => s.results);
  const drawing = find(area.drawing);
  const chosen = find(area.open[group]) ?? panelsOf(group)[0];
  const open = chosen?.isDrawing ? drawing : chosen;
  const isMissing = group !== "prepare" && !results && !open?.worksWithoutResults;
  useOpenRequest(
    (id) => find(id) !== undefined,
    (id) => show(find(id)!),
  );
  // New components are drawn in the network, so go there when one is started.
  useOpenRequest(
    (id) => id === NEW_COMPONENT && group !== "prepare",
    () => drawing && show(drawing),
  );

  const isDrawn = open?.hasDrawing && !isMissing;
  const share = useSplit((s) => s.share);
  const heights = share === null ? undefined : ({ "--above": share, "--below": 1 - share } as CSSProperties);
  useTold("panel", open?.id);
  const tabs = useRef<HTMLDivElement>(null);
  useTabFocus(open, tabs);
  const hasSelection = useStore((s) => s.session!.selection.length > 0);
  // data-agent: open_panel.panel show_overview.drawing look_at.components
  useCommands([
    ...tabCommands(drawing),
    ...DRAWINGS.map((panel): Command => ({
      title: `Draw the network as a ${panel.title.toLowerCase()}`,
      section: "View",
      isDisabled: panel === drawing && isNetworkDrawn(),
      run: () => (isNetworkDrawn() ? chooseDrawing(panel.id) : goTo(panel.id)),
    })),
    {
      title: hasSelection ? "Zoom to the selection" : "Zoom to the whole network",
      section: "View",
      words: "fit center find",
      keys: ["F"],
      notInFields: true,
      run: () => lookAt(useStore.getState().session!.selection),
    },
  ]);
  useTold("drawing", isDrawn ? drawing?.id : null);
  // If no view here takes a request, open one that does. It gets the request then.
  const requests = useOpened((s) => s.requests);
  const isReady = useResultsReady();
  useEffect(() => {
    const { look_at, place_in_schematic, play_results } = useOpened.getState().requests;
    if (isReady && play_results?.length) return show(find("overview")!);
    const next = look_at?.[0];
    if (!next && !place_in_schematic?.length) return;
    const wanted = (next ? find(next.drawing) : find("schematic")) ?? drawing;
    if (!wanted) return;
    if (isDrawn || open?.isDrawing) chooseDrawing(wanted.id);
    else show(wanted);
  }, [requests, isReady]);
  // Only the map has shapes.
  useRequest("show_shapes", ({ colors }) => {
    // The overview of the results may still load them, so it does not count as drawn yet.
    if (isNetworkDrawn() || (colors && isOfResults(colors))) chooseDrawing("map");
    else show(find("map")!);
  });

  return (
    <main>
      <div className="tabs" ref={tabs}>
        <div className="groups" role="tablist" aria-label="Areas">
          {(Object.keys(GROUPS) as Group[]).map((key) => (
            <button
              data-agent="open_panel.panel"
              key={key}
              role="tab"
              aria-selected={key === group}
              data-open={key === group && isAlone(key)}
              title={isAlone(key) ? withKeys(GROUPS[key], keysOf(tabsOf(key)[0]!)) : undefined}
              onClick={() => useArea.setState({ group: key })}
            >
              {GROUPS[key]}
              {key === "analyze" && <ResultsMark isOpen={group === key} />}
              {key === "report" && <NewInReport />}
            </button>
          ))}
        </div>
        {!isAlone(group) && (
          <div className="group" role="tablist" aria-label={GROUPS[group]}>
            {tabsOf(group).map((panel) => (
              <button
                data-agent="open_panel.panel"
                key={panel.id}
                role="tab"
                aria-selected={panel === open || Boolean(panel.isDrawing && open?.isDrawing)}
                data-open={panel === open || Boolean(panel.isDrawing && open?.isDrawing)}
                title={withKeys(titleOf(panel), keysOf(panel))}
                onClick={() => show(panel.isDrawing && drawing ? drawing : panel)}
              >
                {titleOf(panel)}
              </button>
            ))}
          </div>
        )}
      </div>
      <ScopeLine panel={open} />
      <Slot name="main-header" />
      <div className="split">
      {isMissing ? (
        <div className="views">
          <Slot name="no-results" />
        </div>
      ) : (
        <div className="stack" data-split={share !== null} style={heights}>
          {(open?.isDrawing || open?.hasDrawing) && drawing && (
            <div className="views drawing">
              <Show
                key={`${group} ${drawing.id}`}
                panel={drawing}
                withResults={open.hasDrawing}
              />
              {open.hasDrawing && <Slot name="main-status" />}
              <div className="corner" data-floats>
              <CarrierChoice withResults={open.hasDrawing} />
              <CompositeChoice withResults={open.hasDrawing} />
              {drawing.id === "map" && <ShapeChoice withResults={open.hasDrawing} />}
              <div className="switch" role="group" aria-label="Draw the network as">
                {DRAWINGS.map(({ id, title }) => (
                  <button
                    data-agent="open_panel.panel show_overview.drawing"
                    key={id}
                    aria-pressed={id === drawing.id}
                    onClick={() => chooseDrawing(id)}
                  >
                    {title}
                  </button>
                ))}
              </div>
              </div>
            </div>
          )}
          {(open?.isDrawing || open?.hasDrawing) && drawing && <Splitter />}
          {open?.isDrawing && (
            <div className="views below of-inputs">
              <Slot name="below-inputs" />
            </div>
          )}
          {open && !open.isDrawing && (
            <div className={open.hasDrawing ? "views below" : "views"}>
              <Show key={open.id} panel={open} />
            </div>
          )}
        </div>
      )}
      <Slot name="beside-views" />
      </div>
      {/* At the end, so that nothing above moves when it comes. */}
      <Slot name="main-footer" />
    </main>
  );
}

/** How many figures were added since the report was last open. */
function NewInReport() {
  const network = useStore((s) => s.session!.network.id);
  const count = useFigures((s) => s.news[network]?.length ?? 0);
  return count > 0 ? <small className="count" aria-label={`${count} new`}>{count}</small> : null;
}

/** Says beside the title if the results are new or outdated. */
function ResultsMark({ isOpen }: { isOpen: boolean }) {
  const outdated = useStore((s) => s.results?.outdated ?? false);
  const run = useStore((s) => s.session!.optimization);
  const isNew = useFresh((s) => s.isNew);
  const network = useStore((s) => s.session!.network.id);
  const before = useRef({ network, status: run?.status });
  const hasResults = useStore((s) => s.session!.results !== null);
  useEffect(() => {
    // Another network has a run of its own.
    const wasRunning = before.current.network === network && ["queued", "running"].includes(before.current.status ?? "");
    before.current = { network, status: run?.status };
    if (wasRunning && run?.status === "solved") setFresh(true);
    // The log says why.
    if (wasRunning && run?.status === "failed") openPanel("solver");
  }, [network, run?.id, run?.status]);
  useEffect(() => {
    if (isOpen) setFresh(false);
  }, [isOpen, isNew]);
  useEffect(() => setFresh(false), [network]);

  if (outdated)
    return (
      <small className="warning" title="The network changed since. Optimize again to update them.">
        outdated
      </small>
    );
  return isNew && hasResults && !isOpen ? <i className="new" role="img" aria-label="new" /> : null;
}
