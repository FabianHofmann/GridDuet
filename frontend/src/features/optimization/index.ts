import { defineFeature } from "../../core/panels";
import { OptimizeButton } from "./OptimizeButton";
import { RunStatus } from "./RunStatus";

export default defineFeature({
  panels: [
    { id: "optimize", title: "Optimize", slot: "toolbar", order: 30, component: OptimizeButton },
    { id: "run", title: "Run", slot: "bottom-status", order: 10, component: RunStatus },
  ],
});
