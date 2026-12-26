import { Lightbulb } from "lucide-react";
import { openPanel } from "../../../core/opened";

/** Opens the results of the selection, with what drives them. */
export const ExplainButton = () => (
  <button
    data-agent="open_panel.panel explain_result"
    className="explain-button"
    title="See what drives this, and ask the agent about it"
    onClick={() => openPanel("explain")}
  >
    <Lightbulb /> Explain
  </button>
);
