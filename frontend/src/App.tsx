import { useEffect, useState } from "react";
import { hasToken } from "./api";
import { BottomPanel } from "./BottomPanel";
import { Confirmation } from "./Confirmation";
import { Explorer } from "./Explorer";
import { Inspector } from "./Inspector";
import { MapView } from "./MapView";
import { Schematic } from "./Schematic";
import { connect, useStore } from "./store";
import { TopBar } from "./TopBar";

const VIEWS = ["Schematic", "Both", "Map"] as const;

export function App() {
  const { connected, session, error } = useStore();
  const [view, setView] = useState<(typeof VIEWS)[number]>("Both");
  useEffect(() => (hasToken ? connect() : undefined), []);

  const unsaved = session?.network.unsaved_changes;
  const title = session?.network.name || "Unnamed network";
  useEffect(() => {
    if (session) document.title = `${unsaved ? "● " : ""}${title} – PyPSA GUI`;
  }, [title, unsaved, session === null]);

  if (!hasToken)
    return (
      <p className="notice">
        This page needs a token. Open the address that <code>pypsa-gui</code> printed at
        its start.
      </p>
    );
  if (!session) return <p className="notice">Connecting to the backend …</p>;

  return (
    <div className="app">
      <TopBar />
      {!connected && <div className="banner">Connection lost. Trying again …</div>}
      {error && (
        <div className="banner" role="alert">
          {error}
          <button onClick={() => useStore.setState({ error: null })}>Close</button>
        </div>
      )}
      <Explorer />
      <main>
        <div className="tabs" role="tablist" aria-label="View">
          {VIEWS.map((v) => (
            <button key={v} role="tab" aria-selected={v === view} onClick={() => setView(v)}>
              {v}
            </button>
          ))}
          <Legend />
        </div>
        <div className="views">
          {view !== "Map" && <Schematic />}
          {view !== "Schematic" && <MapView />}
        </div>
      </main>
      <Inspector />
      <BottomPanel />
      <Confirmation />
    </div>
  );
}

function Legend() {
  const results = useStore((s) => s.results);
  if (!results) return null;
  return (
    <span className="legend">
      Highest line loading: 0 % <i className="ramp" /> 100 %
      {results.outdated && " (outdated)"}
    </span>
  );
}
