import { CircleStop, SlidersHorizontal, Zap } from "lucide-react";
import { useEffect } from "react";
import { useArea } from "../../core/area";
import { useCommands } from "../../core/commands";
import { useFresh } from "../../core/fresh";
import { withKeys } from "../../core/keys";
import { openPanel, useRequest } from "../../core/opened";
import { act, useStore } from "../../core/store";
import { useTold } from "../../core/view";
import { enter, show } from "./drafts";
import { useNetworkSettings, useReadSettings } from "./network";
import { optimize } from "./run";
import { choose, fromArguments, isChanged, toArguments, useSolver } from "./settings";
import "./optimization.css";

function openPage(page: "settings" | "sensitivity") {
  enter(useStore.getState().session!.network.id);
  show(page);
  openPanel("optimization");
}

export function OptimizeButtons() {
  const running = useStore((s) => s.session!.optimization?.status === "running");
  const solver = useSolver();
  // The drafts of the shown network, also before someone looks at them.
  const network = useStore((s) => s.session!.network.id);
  useEffect(() => enter(network), [network]);
  useReadSettings();
  const hasOwn = useNetworkSettings((s) => (s.found?.changed.length ?? 0) > 0) || isChanged(solver);
  useRequest("set_solver_settings", (request) => choose(fromArguments(request)));
  useTold("solver_settings", toArguments(solver));
  // data-agent: optimize cancel_optimization show_optimization.part
  useCommands([
    {
      title: "Optimize",
      section: "Network",
      words: "solve run",
      // Without Shift, it adds the entry of a list that has the cursor to the selection.
      keys: ["Mod+Shift+Enter"],
      notInFields: true,
      isDisabled: running,
      run: optimize,
    },
    {
      title: "Cancel the optimization",
      section: "Network",
      words: "stop",
      isDisabled: !running,
      run: () => act("cancel_optimization"),
    },
    {
      title: "Optimization settings",
      section: "Network",
      words: "solver options arguments snapshots losses unit commitment",
      run: () => openPage("settings"),
    },
    {
      title: "Sensitivity to one value",
      section: "Network",
      words: "sweep several optimizations runs vary limit cost parameter",
      run: () => openPage("sensitivity"),
    },
  ]);
  const isNew = useFresh((s) => s.isNew) && !running;
  return (
    <>
      {isNew && (
        <button
          data-agent="open_panel.panel"
          className="link show-results"
          onClick={() => useArea.setState({ group: "output" })}
        >
          Show the results
        </button>
      )}
      <button
        data-agent="show_optimization.part"
        className="quiet icon"
        aria-label="Optimization settings"
        title={hasOwn ? "Optimization settings (changed)" : "Optimization settings"}
        data-changed={hasOwn}
        onClick={() => openPage("settings")}
      >
        <SlidersHorizontal />
      </button>
      {running ? (
        <button data-agent="cancel_optimization" onClick={() => act("cancel_optimization")}>
          <CircleStop /> Cancel
        </button>
      ) : (
        <button data-agent="optimize" className="primary" title={withKeys("Optimize", "Mod+Shift+Enter")} onClick={optimize}>
          <Zap /> Optimize
        </button>
      )}
    </>
  );
}
