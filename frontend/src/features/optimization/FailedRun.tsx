import { MessageCircleQuestion, Repeat, ScrollText, Workflow, Zap } from "lucide-react";
import { askAgent } from "../../core/ask";
import { openPanel } from "../../core/opened";
import { useStore } from "../../core/store";
import { useCheck } from "./check";
import { openPage } from "./drafts";
import { Findings } from "./Findings";
import { optimize } from "./run";
import "./constraints.css";
import "./optimization.css";

/** What went wrong, what may be the cause and what to do next. */
export function FailedRun({ children }: { children?: React.ReactNode }) {
  const message = useStore((s) => s.session!.optimization?.message);
  const kind = useStore((s) => s.session!.optimization?.kind);
  const check = useCheck();
  return (
    <section className="failed-run" aria-label="The last run failed">
      <h2>The last run failed</h2>
      <p>{message}</p>
      {children}
      {check &&
        (check.findings.length > 0 ? (
          <Findings findings={check.findings} title="This may be the cause" />
        ) : (
          <p className="muted">The check of the network has found no cause. The solver log and the agent may help.</p>
        ))}
      <div className="buttons">
        <button data-agent="conversation" onClick={() => askAgent("The last optimization failed. Why, and what can I change?")}>
          <MessageCircleQuestion /> Ask the agent why
        </button>
        <button data-agent="open_panel.panel" onClick={() => openPanel("solver")}>
          <ScrollText /> Solver log
        </button>
        {kind === "sensitivity" || kind === "workflow" ? (
          <button data-agent="show_optimization.part" className="primary" onClick={() => openPage(kind)}>
            {kind === "workflow" ? <Workflow /> : <Repeat />} Change the {kind}
          </button>
        ) : (
          <button data-agent="optimize" className="primary" onClick={optimize}>
            <Zap /> Optimize again
          </button>
        )}
      </div>
    </section>
  );
}
