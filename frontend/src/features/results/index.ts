import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { Legend } from "./Legend";
import { TimeBar } from "./TimeBar";

export default defineFeature({
  panels: [
    {
      id: "analysis",
      title: "Analysis",
      slot: "main",
      order: 40,
      isWide: true,
      component: lazy(() => import("./analysis/AnalysisPanel")),
    },
    {
      id: "results",
      title: "Results",
      slot: "bottom",
      order: 20,
      component: lazy(() => import("./OverviewPanel")),
    },
    {
      id: "dispatch",
      title: "Dispatch",
      slot: "bottom",
      order: 21,
      component: lazy(() => import("./DispatchPanel")),
    },
    {
      id: "details",
      title: "Details",
      slot: "bottom",
      order: 22,
      component: lazy(() => import("./DetailsPanel")),
    },
    { id: "legend", title: "Legend", slot: "main-status", order: 10, component: Legend },
    { id: "time", title: "Time", slot: "main-footer", order: 10, component: TimeBar },
  ],
});
