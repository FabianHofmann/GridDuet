import { lazy } from "react";
import { hasNetworks, hasPeriods } from "../../core/changes";
import { defineFeature } from "../../core/panels";
import { ComparePanel } from "./changes/ComparePanel";
import { CompareCases } from "./changes/CompareCases";
import { InputOverview } from "./InputOverview";
import { Legend } from "./Legend";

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
      order: 60,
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
    {
      id: "compare",
      title: "Compare",
      slot: "main",
      group: "output",
      order: 35,
      hasDrawing: true,
      // Without results, it compares the inputs.
      worksWithoutResults: true,
      isUseful: hasNetworks,
      component: ComparePanel,
    },
    {
      id: "pathway",
      title: "Pathway",
      slot: "main",
      group: "output",
      order: 36,
      hasDrawing: true,
      worksWithoutResults: true,
      isUseful: hasPeriods,
      component: lazy(() => import("./changes/PathwayPanel")),
    },
    {
      id: "report",
      title: "Report",
      slot: "main",
      group: "output",
      order: 40,
      worksWithoutResults: true,
      component: lazy(() => import("./report/ReportPanel")),
    },
    { id: "compare-cases", title: "Compare", slot: "overlay", order: 20, component: CompareCases },
    { id: "input-summary", title: "Key numbers of the inputs", slot: "below-inputs", order: 10, component: InputOverview },
    { id: "legend", title: "Legend", slot: "main-status", order: 10, component: Legend },
  ],
});
