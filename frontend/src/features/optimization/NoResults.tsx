import { Zap } from "lucide-react";
import { useStore } from "../../core/store";
import { optimize } from "./run";
import "./optimization.css";

/** Stands where the results will be. */
export function NoResults() {
  const run = useStore((s) => s.session!.optimization);
  const isRunning = run?.status === "running";
  return (
    <div className="no-results muted">
      <p>{isRunning ? "The solver is running …" : "No results yet. Optimize the network, or ask the agent."}</p>
      {!isRunning && (
        <button data-agent="optimize" className="primary" onClick={optimize}>
          <Zap /> Optimize
        </button>
      )}
    </div>
  );
}
