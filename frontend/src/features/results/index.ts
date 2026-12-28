import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { ChangesPanel } from "./changes/ChangesPanel";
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
      order: 20,
      scope: "charts",
      component: lazy(() => import("./analysis/InputAnalysisPanel")),
    },
    {
      id: "statistics",
      title: "Statistics",
      slot: "main",
      group: "output",
      order: 30,
      scope: "charts",
      component: lazy(() => import("./analysis/AnalysisPanel")),
    },
    {
      id: "changes",
      title: "Changes",
      slot: "main",
      group: "output",
      order: 35,
      scope: { whole: "Compares two cases as a whole", isOfChanges: true },
      hasDrawing: true,
      // Without results, it compares the inputs.
      worksWithoutResults: true,
      component: ChangesPanel,
    },
    {
      id: "report",
      title: "Report",
      slot: "main",
      group: "output",
      order: 40,
      scope: { whole: "Each part of the report has its own selection" },
      worksWithoutResults: true,
      component: lazy(() => import("./report/ReportPanel")),
    },
    { id: "compare-cases", title: "Changes", slot: "overlay", order: 20, component: CompareCases },
    { id: "input-summary", title: "Key numbers of the inputs", slot: "below-inputs", order: 10, component: InputOverview },
    { id: "legend", title: "Legend", slot: "main-status", order: 10, component: Legend },
  ],
});
