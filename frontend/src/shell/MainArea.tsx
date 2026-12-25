import { useEffect, useRef, useState } from "react";
import { useArea } from "../core/area";
import { INSPECTOR } from "../core/draft";
import { openPanel, useOpened, useOpenRequest } from "../core/opened";
import type { Group, Panel } from "../core/panels";
import { useStore } from "../core/store";
import { panelsIn } from "./features";
import { Show, Slot } from "./Slot";

const PANELS = panelsIn("main");
const DRAWINGS = PANELS.filter((panel) => panel.isDrawing);
const GROUPS: Record<Group, string> = { network: "Network", results: "Results" };
const panelsOf = (group: Group) => PANELS.filter((panel) => panel.group === group);
const find = (id: string | null | undefined) => PANELS.find((panel) => panel.id === id);

// Other features ask for it before any panel was opened.
useArea.setState({ drawing: DRAWINGS[0]?.id ?? null });

function show(panel: Panel) {
  const group = panel.group!;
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
  const open = find(area.open[group]) ?? panelsOf(group)[0];
  const drawing = find(area.drawing);
  const isMissing = group === "results" && !results;
  useOpenRequest(
    (id) => find(id) !== undefined,
    (id) => show(find(id)!),
  );
  // New components are drawn in the network, so go there when one is started.
  useOpenRequest(
    (id) => id === INSPECTOR && group === "results" && useStore.getState().draft !== null,
    () => drawing && show(drawing),
  );

  // If no view here can follow, open one that can. It takes the request once it is there.
  const lookAt = useOpened((s) => s.requests.look_at);
  const place = useOpened((s) => s.requests.place_in_schematic);
  useEffect(() => {
    const { requests } = useOpened.getState();
    const isWaiting = (lookAt && requests.look_at) || (place && requests.place_in_schematic);
    const wanted = find(place ? "schematic" : lookAt?.drawing) ?? drawing;
    if (!isWaiting || !wanted) return;
    if (open?.hasDrawing && !isMissing) useArea.setState({ drawing: wanted.id });
    else show(wanted);
  }, [lookAt, place]);

  return (
    <main>
      <div className="tabs">
        <div className="groups" role="tablist" aria-label="Network or results">
          {(Object.keys(GROUPS) as Group[]).map((key) => (
            <button
              data-agent="open_panel.panel"
              key={key}
              role="tab"
              aria-selected={key === group}
              onClick={() => useArea.setState({ group: key })}
            >
              {GROUPS[key]}
              {key === "results" && <ResultsMark isOpen={group === key} />}
            </button>
          ))}
        </div>
        <div className="group" role="tablist" aria-label={GROUPS[group]}>
          {panelsOf(group).map((panel) => (
            <button
              data-agent="open_panel.panel"
              key={panel.id}
              role="tab"
              aria-selected={panel === open}
              onClick={() => show(panel)}
            >
              {panel.title}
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
          {open?.hasDrawing && drawing && (
            <div className="views drawing">
              <Show key={drawing.id} panel={drawing} withResults />
              <Slot name="main-status" />
              <div className="switch" role="group" aria-label="Draw the network as">
                {DRAWINGS.map(({ id, title }) => (
                  <button
                    data-agent="show_dispatch.drawing"
                    key={id}
                    aria-pressed={id === drawing.id}
                    onClick={() => useArea.setState({ drawing: id })}
                  >
                    {title}
                  </button>
                ))}
              </div>
            </div>
          )}
          {open && (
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
