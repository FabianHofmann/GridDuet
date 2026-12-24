import { ChevronDown, ChevronsDown, ChevronsUp } from "lucide-react";
import { useState } from "react";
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

  return (
    <footer className={size}>
      <div className="tabs" role="tablist" aria-label="Panel">
        {PANELS.map(({ id, title }) => (
          <button
            key={id}
            role="tab"
            aria-selected={id === open && !isFolded}
            onClick={() => {
              setOpen(id);
              if (isFolded) setBottom("normal");
              if (!used.includes(id)) setUsed([...used, id]);
            }}
          >
            {title}
          </button>
        ))}
        <Slot name="bottom-status" />
        <span className="spacer" />
        {!isFolded && (
          <button
            className="quiet icon"
            aria-label="Fold"
            title="Fold"
            onClick={() => setBottom("folded")}
          >
            <ChevronDown />
          </button>
        )}
        <button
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
