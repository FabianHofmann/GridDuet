import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { ChangesPanel } from "./changes/ChangesPanel";
import { CompareCases } from "./changes/CompareCases";
import { ExplainPanel } from "./explain/ExplainPanel";
import { InputOverview } from "./InputOverview";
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
      id: "report",
      title: "Report",
      slot: "main",
      group: "output",
      order: 40,
      worksWithoutResults: true,
      component: lazy(() => import("./report/ReportPanel")),
    },
    { id: "explain", title: "Explain", slot: "right", order: 30, component: ExplainPanel },
    { id: "changes", title: "Changes", slot: "right", order: 35, component: ChangesPanel },
    { id: "compare-cases", title: "Changes", slot: "overlay", order: 20, component: CompareCases },
    { id: "input-summary", title: "Key numbers of the inputs", slot: "below-inputs", order: 10, component: InputOverview },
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
