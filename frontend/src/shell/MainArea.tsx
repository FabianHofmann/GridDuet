import { useEffect, useRef, useState } from "react";
import { useArea } from "../core/area";
import { openPanel, useOpenRequest } from "../core/opened";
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
  useNetworkForDrafts(drawing);

  return (
    <main>
      <div className="tabs">
        <div className="groups" role="tablist" aria-label="Network or results">
          {(Object.keys(GROUPS) as Group[]).map((key) => (
            <button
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
        <>
          {open?.hasDrawing && drawing && (
            <div className="views drawing">
              <Show key={drawing.id} panel={drawing} withResults />
              <Slot name="main-status" />
              <div className="switch" role="group" aria-label="Draw the network as">
                {DRAWINGS.map(({ id, title }) => (
                  <button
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
        </>
      )}
    </main>
  );
}

/** New components are drawn in the network, so go there when one is started. */
function useNetworkForDrafts(drawing: Panel | undefined) {
  const isDrafting = useStore((s) => s.draft !== null);
  useEffect(() => {
    if (isDrafting && drawing && useArea.getState().group === "results") show(drawing);
  }, [isDrafting]);
}

/** Says beside the title if the results are new or outdated. */
function ResultsMark({ isOpen }: { isOpen: boolean }) {
  const outdated = useStore((s) => s.results?.outdated ?? false);
  const run = useStore((s) => s.session!.optimization);
  const [isNew, setNew] = useState(false);
  const before = useRef(run?.status);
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

  if (outdated)
    return (
      <small className="warning" title="The network changed since. Optimize again to update them.">
        outdated
      </small>
    );
  return isNew && !isOpen ? <i className="new" role="img" aria-label="new" /> : null;
}
