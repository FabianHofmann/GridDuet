import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { Legend } from "./Legend";

export default defineFeature({
  panels: [
    {
      id: "results",
      title: "Results",
      slot: "bottom",
      order: 20,
      component: lazy(() => import("./ResultsPanel")),
    },
    { id: "legend", title: "Legend", slot: "main-status", order: 10, component: Legend },
  ],
});
