import { useStore } from "../../core/store";
import "./optimization.css";

export function RunStatus() {
  const run = useStore((s) => s.session!.optimization);
  const isOutdated = useStore((s) => s.session!.results?.outdated ?? false);
  if (!run) return null;
  // Green would say that the numbers are right.
  const isOld = run.status === "solved" && isOutdated;
  return (
    <span className={`run ${isOld ? "outdated" : run.status}`} role="status">
      {run.message}
      {isOld && " The network has changed since."}
    </span>
  );
}
