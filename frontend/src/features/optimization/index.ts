import { defineFeature } from "../../core/panels";
import { OptimizeButtons } from "./OptimizeButtons";
import { RunStatus } from "./RunStatus";
import { SolverLog } from "./SolverLog";

export default defineFeature({
  panels: [
    { id: "optimize", title: "Optimize", slot: "toolbar", order: 30, component: OptimizeButtons },
    { id: "solver", title: "Solver", slot: "bottom", order: 15, component: SolverLog },
    { id: "run", title: "Run", slot: "bottom-status", order: 10, component: RunStatus },
  ],
});
