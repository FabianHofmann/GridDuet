import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { Inspector } from "./Inspector";
import { SeriesEditor } from "./SeriesEditor";

export default defineFeature({
  panels: [
    { id: "inspector", title: "Properties", slot: "right", order: 10, component: Inspector },
    {
      id: "table",
      title: "Table",
      slot: "main",
      group: "network",
      order: 30,
      component: lazy(() => import("./TableView")),
    },
    { id: "series", title: "Time series", slot: "overlay", order: 5, component: SeriesEditor },
  ],
});
