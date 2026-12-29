import { Zap } from "lucide-react";
import { useStore } from "../../core/store";
import { Bird } from "../../ui/Bird";
import { FailedRun } from "./FailedRun";
import { optimize } from "./run";
import "./optimization.css";

/** Stands where the results will be. */
export function NoResults() {
  const status = useStore((s) => s.session!.optimization?.status);
  const message = useStore((s) => s.session!.optimization?.message);
  if (status === "failed") return <FailedRun />;
  return (
    <div className="no-results muted">
      <Bird />
      <p>{status === "running" ? "The solver is running …" : status === "queued" ? message : "No results yet. Optimize the network, or ask the agent."}</p>
      {status !== "running" && status !== "queued" && (
        <button data-agent="optimize" className="primary" onClick={optimize}>
          <Zap /> Optimize
        </button>
      )}
    </div>
  );
}
