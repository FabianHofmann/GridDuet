import { ChevronsLeft, ChevronsRight, Sparkles } from "lucide-react";
import { useRef } from "react";
import { flushSync } from "react-dom";
import { useCommands } from "../core/commands";
import { withKeys } from "../core/keys";
import { goTo, useOpenRequest } from "../core/opened";
import { foldRight, useFoldWhenNarrow, useRight } from "../core/right";
import { useStore } from "../core/store";
import { useTold } from "../core/view";
import { panelsIn } from "./features";
import { Show, openCommands } from "./Slot";

const PANELS = panelsIn("right");
const FOLD = "Mod+Shift+B";

/** The talk with the agent. It folds to a narrow strip, and goes on there. */
export function RightArea() {
  const isFolded = useRight((s) => s.isFolded);
  const hasProposal = useStore((s) => s.session!.proposal !== null);
  const area = useRef<HTMLElement>(null);
  useFoldWhenNarrow();
  /** The button that was pressed goes away, so the cursor moves to the one that undoes it. */
  const fold = (isFolded: boolean) => {
    const hadCursor = area.current!.contains(document.activeElement);
    flushSync(() => foldRight(isFolded));
    if (hadCursor) area.current!.querySelector<HTMLElement>("[data-agent='open_panel.size']")?.focus();
  };
  useOpenRequest(
    (id) => PANELS.some((panel) => panel.id === id),
    (_, size) => foldRight(size === "folded"),
  );
  useTold("right", { size: isFolded ? "folded" : "normal" });
  // data-agent: open_panel.panel open_panel.size
  useCommands([
    ...openCommands(PANELS.filter(({ keys }) => keys)),
    {
      title: isFolded ? "Open the agent on the right" : "Fold the agent on the right",
      section: "View",
      words: "chat hide sidebar",
      keys: [FOLD],
      run: () => fold(!isFolded),
    },
  ]);
  return (
    <section className="right" aria-label="Agent" ref={area} data-folded={isFolded}>
      {isFolded ? (
        <div className="strip" role="toolbar" aria-label="Panel on the right" aria-orientation="vertical">
          <button data-agent="open_panel.size" title={withKeys("Open the agent", FOLD)} onClick={() => fold(false)}>
            <ChevronsLeft /> Open
          </button>
          <button data-agent="open_panel.panel" title="Talk to the agent" onClick={() => goTo("agent")}>
            <Sparkles /> Agent
            {hasProposal && <i className="new" role="img" aria-label="proposes changes" title="It proposes changes" />}
          </button>
        </div>
      ) : (
        <h2>
          <Sparkles /> Agent
          <span className="spacer" />
          <button
            data-agent="open_panel.size"
            className="quiet icon"
            aria-label="Fold the agent"
            title={withKeys("Fold", FOLD)}
            onClick={() => fold(true)}
          >
            <ChevronsRight />
          </button>
        </h2>
      )}
      {/* The talk goes on while it is folded. */}
      <div className="right-panels" hidden={isFolded}>
        {PANELS.map((panel) => (
          <Show key={panel.id} panel={panel} />
        ))}
      </div>
    </section>
  );
}
