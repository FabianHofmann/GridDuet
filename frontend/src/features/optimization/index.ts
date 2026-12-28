import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { LimitCommands } from "./Limits";
import { NoResults } from "./NoResults";
import { OptimizeButtons } from "./OptimizeButtons";
import { RunStatus } from "./RunStatus";
import { SolverLog } from "./SolverLog";

export default defineFeature({
  panels: [
    { id: "optimize", title: "Optimize", slot: "toolbar", order: 30, component: OptimizeButtons },
    {
      id: "optimization",
      title: "Optimization",
      slot: "main",
      group: "input",
      order: 50,
      scope: { whole: "The optimization is always about the whole network" },
      component: lazy(() => import("./OptimizationPanel")),
    },
    { id: "limit-commands", title: "Limits", slot: "overlay", order: 30, component: LimitCommands },
    { id: "no-results", title: "Results", slot: "no-results", order: 10, component: NoResults },
    { id: "solver", title: "Solver", slot: "bottom", order: 15, component: SolverLog },
    { id: "run", title: "Run", slot: "bottom-status", order: 10, component: RunStatus },
  ],
});
