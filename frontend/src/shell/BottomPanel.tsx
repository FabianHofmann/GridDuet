import { ChevronDown, ChevronsDown, ChevronsUp } from "lucide-react";
import { useState } from "react";
import { useOpenRequest } from "../core/opened";
import { useTold } from "../core/view";
import { panelsIn } from "./features";
import { setBottom, useLayout } from "./layout";
import { Show, Slot } from "./Slot";

const PANELS = panelsIn("bottom");

export function BottomPanel() {
  const [open, setOpen] = useState(PANELS[0]?.id);
  const [used, setUsed] = useState<string[]>([]);
  const size = useLayout((s) => s.bottom);
  const isFolded = size === "folded";
  const isTall = size === "tall";

  const show = (id: string) => {
    setOpen(id);
    if (useLayout.getState().bottom === "folded") setBottom("normal");
    setUsed((old) => (old.includes(id) ? old : [...old, id]));
  };
  useOpenRequest(
    (id) => PANELS.some((panel) => panel.id === id),
    (id, wanted) => {
      show(id);
      if (wanted) setBottom(wanted);
    },
  );

  useTold("bottom", { panel: open, size });

  return (
    <footer className={size}>
      <div className="tabs" role="tablist" aria-label="Panel">
        {PANELS.map(({ id, title }) => (
          <button
            data-agent="open_panel.panel"
            key={id}
            role="tab"
            aria-selected={id === open && !isFolded}
            onClick={() => show(id)}
          >
            {title}
          </button>
        ))}
        <Slot name="bottom-status" />
        <span className="spacer" />
        {!isFolded && (
          <button
            data-agent="open_panel.size"
            className="quiet icon"
            aria-label="Fold"
            title="Fold"
            onClick={() => setBottom("folded")}
          >
            <ChevronDown />
          </button>
        )}
        <button
          data-agent="open_panel.size"
          className="quiet icon"
          aria-label={isTall ? "Smaller" : "Larger"}
          title={isTall ? "Smaller" : "Larger"}
          onClick={() => setBottom(isTall || isFolded ? "normal" : "tall")}
        >
          {isTall ? <ChevronsDown /> : <ChevronsUp />}
        </button>
      </div>
      {PANELS.filter(({ id, keepAlive }) => (id === open && !isFolded) || (keepAlive && used.includes(id))).map(
        (panel) => (
          <Show key={panel.id} panel={panel} visible={panel.id === open && !isFolded} />
        ),
      )}
    </footer>
  );
}
