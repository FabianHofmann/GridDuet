import { useEffect } from "react";
import { hasToken } from "../core/api";
import { useFollowAgent } from "../core/opened";
import { connect, useStore } from "../core/store";
import { useTheme } from "../core/theme";
import { useTold } from "../core/view";
import { CommandPalette } from "./CommandPalette";
import { useKeys } from "./useKeys";
import { BottomPanel } from "./BottomPanel";
import { NoticeBar } from "./NoticeBar";
import { RightArea } from "./RightArea";
import { LeftPanel } from "./LeftPanel";
import { MainArea } from "./MainArea";
import { Slot } from "./Slot";
import { UnsavedDialog } from "./UnsavedDialog";
import { TopBar } from "./TopBar";

export function App() {
  const { connected, session, error } = useStore();
  useEffect(() => (hasToken ? connect() : undefined), []);

  // Draws the page again, because many colours are not in its style sheets.
  const { theme, isDark } = useTheme();
  useTold("theme", { chosen: theme, is_dark: isDark });
  useFollowAgent();
  useKeys();

  const unsaved = session?.network.unsaved_changes;
  const title = session?.network.name || "Unnamed network";
  useEffect(() => {
    if (session) document.title = `${unsaved ? "● " : ""}${title} – GridDuet`;
  }, [title, unsaved, session === null]);

  if (!hasToken)
    return (
      <p className="notice">
        This page needs a token. Open the address that <code>gridduet</code> printed at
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
          <button data-agent="page" onClick={() => useStore.setState({ error: null })}>Close</button>
        </div>
      )}
      <LeftPanel />
      <MainArea />
      <RightArea />
      <BottomPanel />
      <Slot name="overlay" />
      <CommandPalette />
      <NoticeBar />
      <UnsavedDialog />
    </div>
  );
}
