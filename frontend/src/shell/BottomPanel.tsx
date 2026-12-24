import { ChevronsDown, ChevronsUp } from "lucide-react";
import { useState } from "react";
import { useOpenRequest } from "../core/opened";
import { panelsIn } from "./features";
import { Show, Slot } from "./Slot";

const PANELS = panelsIn("bottom");

export function BottomPanel() {
  const [open, setOpen] = useState(PANELS[0]?.id);
  const [used, setUsed] = useState<string[]>([]);
  const [tall, setTall] = useState(false);

  const show = (id: string) => {
    setOpen(id);
    setUsed((old) => (old.includes(id) ? old : [...old, id]));
  };
  useOpenRequest((id) => PANELS.some((panel) => panel.id === id), show);

  return (
    <footer className={tall ? "tall" : ""}>
      <div className="tabs" role="tablist" aria-label="Panel">
        {PANELS.map(({ id, title }) => (
          <button
            key={id}
            role="tab"
            aria-selected={id === open}
            onClick={() => show(id)}
          >
            {title}
          </button>
        ))}
        <Slot name="bottom-status" />
        <span className="spacer" />
        <button
          className="quiet icon"
          aria-label={tall ? "Smaller" : "Larger"}
          title={tall ? "Smaller" : "Larger"}
          onClick={() => setTall(!tall)}
        >
          {tall ? <ChevronsDown /> : <ChevronsUp />}
        </button>
      </div>
      {PANELS.filter(({ id, keepAlive }) => id === open || (keepAlive && used.includes(id))).map(
        (panel) => (
          <Show key={panel.id} panel={panel} visible={panel.id === open} />
        ),
      )}
    </footer>
  );
}
