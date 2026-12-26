import { useRef, useState } from "react";
import { useCommands } from "../core/commands";
import { useOpenRequest } from "../core/opened";
import { useTold } from "../core/view";
import { panelsIn } from "./features";
import { Show, Slot, openCommands, tabTitle, useTabFocus } from "./Slot";

const PANELS = panelsIn("right");

/** Panels beside the network, one at a time. Each stays alive once it was open. */
export function RightArea() {
  const [open, setOpen] = useState(PANELS[0]?.id);
  const [used, setUsed] = useState(PANELS.slice(0, 1).map(({ id }) => id));
  const show = (id: string) => {
    setOpen(id);
    setUsed((old) => (old.includes(id) ? old : [...old, id]));
  };
  useOpenRequest((id) => PANELS.some((panel) => panel.id === id), show);

  useTold("beside", open);
  const tabs = useRef<HTMLDivElement>(null);
  useTabFocus(PANELS.find(({ id }) => id === open), tabs);
  // data-agent: open_panel.panel
  useCommands(openCommands(PANELS));

  return (
    <section className="right">
      <div ref={tabs} className="tabs" role="tablist" aria-label="Beside the network">
        {PANELS.map((panel) => (
          <button
            data-agent="open_panel.panel"
            key={panel.id}
            role="tab"
            aria-selected={panel.id === open}
            data-open={panel.id === open}
            title={tabTitle(panel)}
            onClick={() => show(panel.id)}
          >
            {panel.title}
          </button>
        ))}
      </div>
      {PANELS.filter(({ id }) => used.includes(id)).map((panel) => (
        <div key={panel.id} className="beside" hidden={panel.id !== open}>
          {panel.id === "inspector" && <Slot name="above-selected" />}
          <Show panel={panel} visible={panel.id === open} />
          {panel.id === "inspector" && <Slot name="selected" />}
        </div>
      ))}
      {panelsIn("conversation").map((panel) => (
        <Show key={panel.id} panel={panel} visible={open === "agent"} />
      ))}
    </section>
  );
}
