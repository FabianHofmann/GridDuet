import { ChevronDown, ChevronUp, ChevronsDown, ChevronsUp, Sparkles } from "lucide-react";
import { useRef, useState } from "react";
import { useCommands } from "../core/commands";
import { useOpenRequest } from "../core/opened";
import { useStore } from "../core/store";
import { useTold } from "../core/view";
import { panelsIn } from "./features";
import type { Size } from "./layout";
import { Show, Slot, openCommands, tabTitle, useTabFocus } from "./Slot";

/** About the selection, one at a time. */
const PANELS = panelsIn("right");
/** The talk with the agent, which is always visible. */
const TALK = panelsIn("conversation");

/** The agent, and below it a pane for what is selected. */
export function RightArea() {
  const [open, setOpen] = useState(PANELS[0]?.id);
  const [size, setSize] = useState<Size>("normal");
  const isFolded = size === "folded";
  const isTall = size === "tall";
  /** Without anything in it, the pane leaves its room to the agent. */
  const isEmpty = useStore((s) => s.session!.selection.length === 0 && s.draft === null) && open === "inspector";
  const show = (id: string) => {
    setOpen(id);
    setSize((old) => (old === "folded" ? "normal" : old));
  };
  useOpenRequest(
    (id) => PANELS.some((panel) => panel.id === id),
    (id, wanted) => {
      // Folding hides both, and the tab stays for the next time.
      if (wanted !== "folded") show(id);
      if (wanted) setSize(wanted);
    },
  );
  // The agent is there already, and only needs room for its answer.
  useOpenRequest(
    (id) => TALK.some((panel) => panel.id === id),
    () => setSize((old) => (old === "tall" ? "normal" : old)),
  );

  useTold("beside", { panel: open, size });
  const tabs = useRef<HTMLDivElement>(null);
  useTabFocus(isFolded ? undefined : PANELS.find(({ id }) => id === open), tabs);
  // data-agent: open_panel.panel open_panel.size
  useCommands([
    ...openCommands([...PANELS, ...TALK.filter(({ keys }) => keys)]),
    {
      title: isFolded ? "Open the pane of the selection" : "Fold the pane of the selection",
      section: "View",
      words: "properties results agent chat hide",
      run: () => setSize(isFolded ? "normal" : "folded"),
    },
  ]);

  return (
    <section className="right">
      <section className="talk" aria-label="Agent">
        <h2>
          <Sparkles /> Agent
        </h2>
        {TALK.map((panel) => (
          <Show key={panel.id} panel={panel} />
        ))}
      </section>
      <section className="selection" data-size={size} data-empty={isEmpty} aria-label="Selection">
        <div ref={tabs} className="tabs" role="tablist" aria-label="About the selection">
          {PANELS.map((panel) => (
            <button
              data-agent="open_panel.panel"
              key={panel.id}
              role="tab"
              aria-selected={panel.id === open && !isFolded}
              data-open={panel.id === open}
              title={tabTitle(panel)}
              onClick={() => show(panel.id)}
            >
              {panel.title}
            </button>
          ))}
          <span className="spacer" />
          {!isFolded && (
            <button
              data-agent="open_panel.size"
              className="quiet icon"
              aria-label={isTall ? "Less room for the selection" : "More room for the selection"}
              title={isTall ? "Smaller" : "Larger"}
              onClick={() => setSize(isTall ? "normal" : "tall")}
            >
              {isTall ? <ChevronsDown /> : <ChevronsUp />}
            </button>
          )}
          <button
            data-agent="open_panel.size"
            className="quiet icon"
            aria-label={isFolded ? "Open the selection" : "Fold the selection"}
            title={isFolded ? "Open" : "Fold"}
            onClick={() => setSize(isFolded ? "normal" : "folded")}
          >
            {isFolded ? <ChevronUp /> : <ChevronDown />}
          </button>
        </div>
        {PANELS.map((panel) => {
          const isShown = panel.id === open && !isFolded;
          return (
            // Hidden ones stay, with what is typed in them.
            <div key={panel.id} className="beside" hidden={!isShown}>
              {panel.id === "inspector" && <Slot name="above-selected" />}
              <Show panel={panel} visible={isShown} />
            </div>
          );
        })}
      </section>
    </section>
  );
}
