import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { LimitCommands } from "./Limits";
import { OldResults } from "./OldResults";
import { NoResults } from "./NoResults";
import { OptimizeButtons } from "./OptimizeButtons";
import { RunStatus } from "./RunStatus";
import { SolverLog } from "./SolverLog";
import { TimeCommands } from "./TimeCommands";

export default defineFeature({
  panels: [
    { id: "optimize", title: "Optimize", slot: "toolbar", order: 30, component: OptimizeButtons },
    {
      id: "optimization",
      title: "Optimization",
      slot: "main",
      group: "prepare",
      order: 50,
      scope: { whole: "The optimization is always about the whole network" },
      component: lazy(() => import("./OptimizationPanel")),
    },
    {
      id: "time",
      title: "Time",
      slot: "main",
      group: "prepare",
      order: 45,
      scope: { whole: "The time axis is that of the whole network" },
      component: lazy(() => import("./TimePage")),
    },
    { id: "time-commands", title: "Time", slot: "overlay", order: 31, component: TimeCommands },
    { id: "limit-commands", title: "Limits", slot: "overlay", order: 30, component: LimitCommands },
    { id: "no-results", title: "Results", slot: "no-results", order: 10, component: NoResults },
    { id: "old-results", title: "Outdated results", slot: "main-header", order: 20, component: OldResults },
    { id: "solver", title: "Solver", slot: "bottom", order: 15, component: SolverLog },
    { id: "run", title: "Run", slot: "bottom-status", order: 10, component: RunStatus },
  ],
});
