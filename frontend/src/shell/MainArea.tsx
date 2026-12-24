import { useState } from "react";
import type { Panel } from "../core/panels";
import { panelsIn } from "./features";
import { setBottom, useLayout } from "./layout";
import { Show, Slot } from "./Slot";

const PANELS = panelsIn("main");

export function MainArea() {
  const [open, setOpen] = useState(PANELS[0]);
  const show = (panel: Panel) => {
    if (panel.isWide && !open?.isWide) setBottom("folded");
    // Back to normal, unless the user has opened it in the meantime.
    if (!panel.isWide && open?.isWide && useLayout.getState().bottom === "folded")
      setBottom("normal");
    setOpen(panel);
  };
  return (
    <main>
      <div className="tabs" role="tablist" aria-label="View">
        {PANELS.map((panel) => (
          <button
            key={panel.id}
            role="tab"
            aria-selected={panel === open}
            onClick={() => show(panel)}
          >
            {panel.title}
          </button>
        ))}
        {!open?.isWide && <Slot name="main-status" />}
      </div>
      <div className="views">{open && <Show key={open.id} panel={open} />}</div>
      <Slot name="main-footer" />
    </main>
  );
}
