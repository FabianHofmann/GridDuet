import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { CompareCases } from "./changes/CompareCases";
import { InputOverview } from "./InputOverview";
import { Legend } from "./Legend";

export default defineFeature({
  panels: [
    {
      id: "overview",
      title: "Overview",
      slot: "main",
      group: "analyze",
      order: 10,
      hasDrawing: true,
      component: lazy(() => import("./OverviewPanel")),
    },
    {
      id: "input_statistics",
      title: "Statistics",
      slot: "main",
      group: "prepare",
      order: 20,
      scope: "charts",
      component: lazy(() => import("./analysis/InputAnalysisPanel")),
    },
    {
      id: "statistics",
      title: "Statistics",
      slot: "main",
      group: "analyze",
      order: 30,
      scope: "charts",
      component: lazy(() => import("./analysis/AnalysisPanel")),
    },
    {
      id: "report",
      title: "Report",
      slot: "main",
      group: "report",
      order: 40,
      scope: { whole: "Each part of the report has its own selection" },
      worksWithoutResults: true,
      component: lazy(() => import("./report/ReportPanel")),
    },
    { id: "input-summary", title: "Key numbers of the inputs", slot: "below-inputs", order: 10, component: InputOverview },
    { id: "legend", title: "Legend", slot: "main-status", order: 10, component: Legend },
    { id: "compare-cases", title: "Changes", slot: "main-status", order: 20, component: CompareCases },
    { id: "report-outline", title: "Outline of the report", slot: "left", order: 20, component: lazy(() => import("./report/Outline")) },
    { id: "report-figure", title: "From the report", slot: "main-header", order: 10, component: lazy(() => import("./report/FigureBar")) },
    { id: "report-added", title: "Added to the report", slot: "beside-views", order: 90, component: lazy(() => import("./report/AddedCard")) },
  ],
});
