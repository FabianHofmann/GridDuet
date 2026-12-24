import { useEffect, useRef, useState } from "react";
import { callAction } from "../../core/api";
import type { Actions } from "../../core/generated";
import { showError, useStore } from "../../core/store";
import "./optimization.css";

const PACE = 700;
const MOST_LINES = 3000;

export function SolverLog() {
  const run = useStore((s) => s.session!.optimization);
  const [log, setLog] = useState<Actions["get_solver_log"]["result"] | null>(null);
  const box = useRef<HTMLPreElement>(null);
  /** Follow the end, unless the user has scrolled up. */
  const follows = useRef(true);

  useEffect(() => {
    let timer = 0;
    let current = true;
    const read = async () => {
      try {
        const next = await callAction("get_solver_log", { limit: MOST_LINES });
        if (current) setLog(next);
      } catch (error) {
        showError(error);
        return;
      }
      if (current && run?.status === "running") timer = window.setTimeout(read, PACE);
    };
    void read();
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [run?.id, run?.status]);
  useEffect(() => {
    if (follows.current && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [log]);

  if (!log?.lines.length)
    return (
      <p className="panel muted">
        {run?.status === "running" ? "Starting …" : "The solver writes here while it runs."}
      </p>
    );
  return (
    <pre
      ref={box}
      className="panel solver-log"
      tabIndex={0}
      aria-label="Solver log"
      onScroll={({ currentTarget: { scrollTop, clientHeight, scrollHeight } }) => {
        follows.current = scrollTop + clientHeight > scrollHeight - 30;
      }}
    >
      {log.total > log.lines.length && `The last ${log.lines.length} of ${log.total} lines\n`}
      {log.lines.join("\n")}
    </pre>
  );
}
