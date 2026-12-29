import { useEffect, useRef, useState } from "react";
import { useStore } from "../core/store";
import "./logo.css";

/** The bolt of the logo flickers while the solver runs, and jumps once when it is done. The same drawing as in public/icon.svg. */
export function Logo() {
  const status = useStore((s) => s.session!.optimization?.status);
  const before = useRef(status);
  const [mood, setMood] = useState<"still" | "busy" | "glad">("still");
  useEffect(() => {
    const wasRunning = before.current === "running";
    before.current = status;
    setMood(status === "running" ? "busy" : wasRunning && status === "solved" ? "glad" : "still");
  }, [status]);
  return (
    <svg className="logo" data-mood={mood} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" />
      <path d="M18 4 8 18h7l-1 10 10-14h-7z" />
    </svg>
  );
}
