import { Sparkles } from "lucide-react";
import { useCommands } from "../core/commands";
import { panelsIn } from "./features";
import { Show, openCommands } from "./Slot";

const PANELS = panelsIn("right");

/** The talk with the agent, which is always visible. */
export function RightArea() {
  // data-agent: open_panel.panel
  useCommands(openCommands(PANELS.filter(({ keys }) => keys)));
  return (
    <section className="right" aria-label="Agent">
      <h2>
        <Sparkles /> Agent
      </h2>
      {PANELS.map((panel) => (
        <Show key={panel.id} panel={panel} />
      ))}
    </section>
  );
}
