import { Lightbulb } from "lucide-react";
import { openPanel } from "../../../core/opened";

/** Opens what drives the results that are shown. */
export const ExplainButton = ({ text = "Explain" }: { text?: string }) => (
  <button
    data-agent="open_panel.panel explain_result"
    className="explain-button"
    title="See what drives this, and ask the agent about it"
    onClick={() => openPanel("explain")}
  >
    <Lightbulb /> {text}
  </button>
);
