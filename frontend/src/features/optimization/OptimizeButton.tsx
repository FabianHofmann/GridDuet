import { act, useStore } from "../../core/store";

export function OptimizeButton() {
  const running = useStore((s) => s.session!.optimization?.status === "running");
  return (
    <button className="primary" disabled={running} onClick={() => act("optimize")}>
      {running ? "Optimizing …" : "Optimize"}
    </button>
  );
}
