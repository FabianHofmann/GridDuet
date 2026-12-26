import { useEffect, useRef, useState } from "react";
import { useArea } from "../core/area";
import { INSPECTOR } from "../core/draft";
import { leaveField, openPanel, useOpened, useOpenRequest } from "../core/opened";
import type { Group, Panel } from "../core/panels";
import { useResultsReady, useStore } from "../core/store";
import { useTold } from "../core/view";
import { CarrierChoice } from "./CarrierChoice";
import { CompositeChoice } from "./CompositeChoice";
import { panelsIn } from "./features";
import { Show, Slot } from "./Slot";

const PANELS = panelsIn("main");
const DRAWINGS = PANELS.filter((panel) => panel.isDrawing);
const GROUPS: Record<Group, string> = { input: "Input", output: "Output" };
const panelsOf = (group: Group) => PANELS.filter((panel) => panel.group === group);
/** The drawings share one tab, and a switch in the view chooses between them. */
const tabsOf = (group: Group) =>
  panelsOf(group).filter((panel) => !panel.isDrawing || panel === DRAWINGS[0]);
const find = (id: string | null | undefined) => PANELS.find((panel) => panel.id === id);

// Other features ask for it before any panel was opened.
useArea.setState({ drawing: DRAWINGS[0]?.id ?? null });

function show(panel: Panel) {
  const group = panel.group!;
  const { group: before, open } = useArea.getState();
  if (before !== group || open[group] !== panel.id) leaveField();
  useArea.setState(({ open, drawing }) => ({
    group,
    open: { ...open, [group]: panel.id },
    drawing: panel.isDrawing ? panel.id : drawing,
  }));
}

export function MainArea() {
  const area = useArea();
  const { group } = area;
  const results = useStore((s) => s.results);
  const drawing = find(area.drawing);
  const chosen = find(area.open[group]) ?? panelsOf(group)[0];
  const open = chosen?.isDrawing ? drawing : chosen;
  const isMissing = group === "output" && !results && !open?.worksWithoutResults;
  useOpenRequest(
    (id) => find(id) !== undefined,
    (id) => show(find(id)!),
  );
  // New components are drawn in the network, so go there when one is started.
  useOpenRequest(
    (id) => id === INSPECTOR && group === "output" && useStore.getState().draft !== null,
    () => drawing && show(drawing),
  );

  const isDrawn = open?.hasDrawing && !isMissing;
  useTold("panel", open?.id);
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
    if (isDrawn || open?.isDrawing) useArea.setState({ drawing: wanted.id });
    else show(wanted);
  }, [requests, isReady]);

  return (
    <main>
      <div className="tabs">
        <div className="groups" role="tablist" aria-label="Input or output">
          {(Object.keys(GROUPS) as Group[]).map((key) => (
            <button
              data-agent="open_panel.panel"
              key={key}
              role="tab"
              aria-selected={key === group}
              onClick={() => useArea.setState({ group: key })}
            >
              {GROUPS[key]}
              {key === "output" && <ResultsMark isOpen={group === key} />}
            </button>
          ))}
        </div>
        <div className="group" role="tablist" aria-label={GROUPS[group]}>
          {tabsOf(group).map((panel) => (
            <button
              data-agent="open_panel.panel"
              key={panel.id}
              role="tab"
              aria-selected={panel === open || Boolean(panel.isDrawing && open?.isDrawing)}
              onClick={() => show(panel.isDrawing && drawing ? drawing : panel)}
            >
              {panel.isDrawing ? "Topology" : panel.title}
            </button>
          ))}
        </div>
      </div>
      <Slot name="main-header" />
      {isMissing ? (
        <div className="views">
          <Slot name="no-results" />
        </div>
      ) : (
        <div className="stack">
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
              <div className="switch" role="group" aria-label="Draw the network as">
                {DRAWINGS.map(({ id, title }) => (
                  <button
                    data-agent="open_panel.panel show_overview.drawing"
                    key={id}
                    aria-pressed={id === drawing.id}
                    onClick={() => useArea.setState({ drawing: id })}
                  >
                    {title}
                  </button>
                ))}
              </div>
              </div>
            </div>
          )}
          {open && !open.isDrawing && (
            <div className={open.hasDrawing ? "views below" : "views"}>
              <Show key={open.id} panel={open} />
            </div>
          )}
        </div>
      )}
    </main>
  );
}

/** Says beside the title if the results are new or outdated. */
function ResultsMark({ isOpen }: { isOpen: boolean }) {
  const outdated = useStore((s) => s.results?.outdated ?? false);
  const run = useStore((s) => s.session!.optimization);
  const [isNew, setNew] = useState(false);
  const before = useRef(run?.status);
  const network = useStore((s) => s.session!.network.id);
  const hasResults = useStore((s) => s.session!.results !== null);
  useEffect(() => {
    const wasRunning = before.current === "running";
    before.current = run?.status;
    if (wasRunning && run?.status === "solved") setNew(true);
    // The log says why.
    if (wasRunning && run?.status === "failed") openPanel("solver");
  }, [run?.id, run?.status]);
  useEffect(() => {
    if (isOpen) setNew(false);
  }, [isOpen, isNew]);
  useEffect(() => setNew(false), [network]);

  if (outdated)
    return (
      <small className="warning" title="The network changed since. Optimize again to update them.">
        outdated
      </small>
    );
  return isNew && hasResults && !isOpen ? <i className="new" role="img" aria-label="new" /> : null;
}
