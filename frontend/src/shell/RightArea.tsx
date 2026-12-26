import { useState } from "react";
import { useOpenRequest } from "../core/opened";
import { useTold } from "../core/view";
import { panelsIn } from "./features";
import { Show, Slot } from "./Slot";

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

  return (
    <section className="right">
      <div className="tabs" role="tablist" aria-label="Beside the network">
        {PANELS.map(({ id, title }) => (
          <button data-agent="open_panel.panel" key={id} role="tab" aria-selected={id === open} onClick={() => show(id)}>
            {title}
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
