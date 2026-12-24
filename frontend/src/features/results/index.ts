import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { Legend } from "./Legend";
import { SelectedResults } from "./SelectedResults";

export default defineFeature({
  panels: [
    {
      id: "overview",
      title: "Overview",
      slot: "main",
      group: "results",
      order: 10,
      component: lazy(() => import("./OverviewPanel")),
    },
    {
      id: "dispatch",
      title: "Dispatch",
      slot: "main",
      group: "results",
      order: 20,
      hasDrawing: true,
      component: lazy(() => import("./DispatchPanel")),
    },
    {
      id: "statistics",
      title: "Statistics",
      slot: "main",
      group: "results",
      order: 30,
      component: lazy(() => import("./analysis/AnalysisPanel")),
    },
    { id: "legend", title: "Legend", slot: "main-status", order: 10, component: Legend },
    {
      id: "selected-results",
      title: "Results",
      slot: "selected",
      order: 10,
      component: SelectedResults,
    },
  ],
});
