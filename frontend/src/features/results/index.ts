import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { ChangesPanel } from "./changes/ChangesPanel";
import { CompareCases } from "./changes/CompareCases";
import { ExplainPanel } from "./explain/ExplainPanel";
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
      order: 35,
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
      id: "report",
      title: "Report",
      slot: "main",
      group: "output",
      order: 40,
      worksWithoutResults: true,
      component: lazy(() => import("./report/ReportPanel")),
    },
    {
      id: "changes",
      title: "Changes",
      slot: "main",
      group: "output",
      order: 50,
      hasDrawing: true,
      // Without results, it compares the inputs.
      worksWithoutResults: true,
      component: ChangesPanel,
    },
    { id: "explain", title: "Results", slot: "right", order: 30, component: ExplainPanel },
    { id: "compare-cases", title: "Changes", slot: "overlay", order: 20, component: CompareCases },
    { id: "legend", title: "Legend", slot: "main-status", order: 10, component: Legend },
  ],
});
