import { useState } from "react";
import { useOpenRequest } from "../core/opened";
import type { Panel } from "../core/panels";
import { panelsIn } from "./features";
import { Show, Slot } from "./Slot";

/** One view per panel, and one that shows the first two side by side. */
function views(): { title: string; panels: Panel[] }[] {
  const single = panelsIn("main").map((panel) => ({ title: panel.title, panels: [panel] }));
  const [first, second, ...others] = single;
  if (!first || !second) return single;
  const both = { title: "Both", panels: [...first.panels, ...second.panels] };
  return [first, both, second, ...others];
}
const VIEWS = views();

export function MainArea() {
  const [open, setOpen] = useState(VIEWS.find((v) => v.panels.length > 1) ?? VIEWS[0]);
  useOpenRequest(
    // A view that shows the panel already can stay.
    (id) => !open?.panels.some((panel) => panel.id === id),
    (id) => setOpen((old) => VIEWS.find(({ panels }) => panels[0]?.id === id) ?? old),
  );
  return (
    <main>
      <div className="tabs" role="tablist" aria-label="View">
        {VIEWS.map((view) => (
          <button
            key={view.title}
            role="tab"
            aria-selected={view === open}
            onClick={() => setOpen(view)}
          >
            {view.title}
          </button>
        ))}
        <Slot name="main-status" />
      </div>
      <Slot name="main-header" />
      <div className="views">
        {open?.panels.map((panel) => <Show key={panel.id} panel={panel} />)}
      </div>
      <Slot name="main-footer" />
    </main>
  );
}
