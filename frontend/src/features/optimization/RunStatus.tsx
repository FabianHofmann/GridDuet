import { useStore } from "../../core/store";
import "./optimization.css";

export function RunStatus() {
  const run = useStore((s) => s.session!.optimization);
  if (!run) return null;
  return (
    <span className={`run ${run.status}`} role="status">
      {run.message}
    </span>
  );
}
