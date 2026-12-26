import { ChevronDown, ChevronsDown, ChevronsUp } from "lucide-react";
import { useRef, useState } from "react";
import { useCommands } from "../core/commands";
import { withKeys } from "../core/keys";
import { goTo, useOpenRequest } from "../core/opened";
import { useTold } from "../core/view";
import { panelsIn } from "./features";
import { setBottom, useLayout } from "./layout";
import { Show, Slot, openCommands, useTabFocus } from "./Slot";

const PANELS = panelsIn("bottom");
const FOLD = "Mod+J";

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
  const tabs = useRef<HTMLDivElement>(null);
  useTabFocus(isFolded ? undefined : PANELS.find(({ id }) => id === open), tabs);
  // data-agent: open_panel.panel open_panel.size
  useCommands([
    ...openCommands(PANELS),
    {
      title: isFolded ? "Open the panel at the bottom" : "Fold the panel at the bottom",
      section: "View",
      words: "log solver terminal hide",
      keys: [FOLD],
      run: () => (isFolded && open ? goTo(open) : setBottom("folded")),
    },
  ]);

  return (
    <footer className={size}>
      <div ref={tabs} className="tabs" role="tablist" aria-label="Panel">
        {PANELS.map(({ id, title }) => (
          <button
            data-agent="open_panel.panel"
            key={id}
            role="tab"
            aria-selected={id === open && !isFolded}
            data-open={id === open}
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
            title={withKeys("Fold", FOLD)}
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
