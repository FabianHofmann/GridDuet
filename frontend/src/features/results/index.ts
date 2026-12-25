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
      group: "output",
      order: 10,
      hasDrawing: true,
      component: lazy(() => import("./OverviewPanel")),
    },
    {
      id: "input_statistics",
      title: "Statistics",
      slot: "main",
      group: "input",
      order: 40,
      component: lazy(() => import("./analysis/InputAnalysisPanel")),
    },
    {
      id: "statistics",
      title: "Statistics",
      slot: "main",
      group: "output",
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
