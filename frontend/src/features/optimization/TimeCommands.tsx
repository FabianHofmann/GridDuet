import { useCommands } from "../../core/commands";
import { goTo } from "../../core/opened";

/** The command that opens it, from everywhere. */
export function TimeCommands() {
  // data-agent: open_panel.panel
  useCommands([
    {
      title: "Time axis and grouped hours",
      section: "Network",
      words: "snapshots first last segments resample aggregate resolution",
      run: () => goTo("time"),
    },
  ]);
  return null;
}
