import { useState } from "react";
import { ResultsPanel } from "./ResultsPanel";
import { useStore } from "./store";
import { TerminalPanel } from "./TerminalPanel";

const TABS = ["Log", "Results", "Terminal"] as const;

export function BottomPanel() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Log");
  const [terminalUsed, setTerminalUsed] = useState(false);
  const [tall, setTall] = useState(false);
  const run = useStore((s) => s.session!.optimization);

  return (
    <footer className={tall ? "tall" : ""}>
      <div className="tabs" role="tablist" aria-label="Panel">
        {TABS.map((t) => (
          <button
            key={t}
            role="tab"
            aria-selected={t === tab}
            onClick={() => {
              setTab(t);
              if (t === "Terminal") setTerminalUsed(true);
            }}
          >
            {t}
          </button>
        ))}
        {run && (
          <span className={`run ${run.status}`} role="status">
            {run.message}
          </span>
        )}
        <span className="spacer" />
        <button onClick={() => setTall(!tall)}>{tall ? "Smaller" : "Larger"}</button>
      </div>
      {tab === "Log" && <Log />}
      {tab === "Results" && <ResultsPanel />}
      {terminalUsed && <TerminalPanel visible={tab === "Terminal"} />}
    </footer>
  );
}

function Log() {
  const log = useStore((s) => s.session!.log);
  return (
    <div className="panel">
      <table>
        <thead>
          <tr>
            <th>When</th>
            <th>Who</th>
            <th>What</th>
            <th>Outcome</th>
          </tr>
        </thead>
        <tbody>
          {[...log].reverse().map((entry) => (
            <tr key={entry.id}>
              <td>{new Date(entry.time).toLocaleTimeString()}</td>
              <td>{entry.actor === "agent" ? "Agent" : "Human"}</td>
              <td>{entry.summary}</td>
              <td>{entry.outcome}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {log.length === 0 && <p className="muted">No changes yet.</p>}
    </div>
  );
}
