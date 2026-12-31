import { TriangleAlert } from "lucide-react";
import { useArea } from "../../core/area";
import { useStore } from "../../core/store";
import { FailedRun } from "./FailedRun";
import { optimize } from "./run";
import "./optimization.css";

/** Stands above results that do not belong to the network as it is now. */
export function OldResults() {
  const isOutput = useArea(({ group }) => group === "analyze");
  const results = useStore((s) => s.session!.results);
  const status = useStore((s) => s.session!.optimization?.status);
  if (!isOutput || !results) return null;
  if (status === "failed")
    return (
      <FailedRun>
        <p>The numbers below are from the run before.</p>
      </FailedRun>
    );
  if (!results.outdated) return null;
  return (
    <p className="old-results" role="note">
      <TriangleAlert /> These results are from before your last changes.
      {status === "running" || status === "queued" ? (
        " New ones are on their way."
      ) : (
        <button data-agent="optimize" className="link" onClick={optimize}>
          Optimize again
        </button>
      )}
    </p>
  );
}
