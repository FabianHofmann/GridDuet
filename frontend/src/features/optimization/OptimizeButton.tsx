import { Zap } from "lucide-react";
import { act, useStore } from "../../core/store";

export function OptimizeButton() {
  const running = useStore((s) => s.session!.optimization?.status === "running");
  return (
    <button className="primary" disabled={running} onClick={() => act("optimize")}>
      <Zap /> {running ? "Optimizing …" : "Optimize"}
    </button>
  );
}
