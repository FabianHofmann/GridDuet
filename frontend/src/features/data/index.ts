import { lazy } from "react";
import { defineFeature } from "../../core/panels";

export default defineFeature({
  panels: [
    {
      id: "data",
      title: "Data",
      slot: "main",
      group: "prepare",
      order: 25,
      hasNoNumber: true,
      scope: { whole: "Published data can fill the whole network" },
      component: lazy(() => import("./DataPage")),
    },
  ],
});
