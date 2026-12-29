import { Zap } from "lucide-react";
import { useStore } from "../../core/store";
import { FailedRun } from "./FailedRun";
import { optimize } from "./run";
import "./optimization.css";

/** Stands where the results will be. */
export function NoResults() {
  const status = useStore((s) => s.session!.optimization?.status);
  if (status === "failed") return <FailedRun />;
  return (
    <div className="no-results muted">
      <p>{status === "running" ? "The solver is running …" : status === "queued" ? "This network is optimized next." : "No results yet. Optimize the network, or ask the agent."}</p>
      {status !== "running" && status !== "queued" && (
        <button data-agent="optimize" className="primary" onClick={optimize}>
          <Zap /> Optimize
        </button>
      )}
    </div>
  );
}
