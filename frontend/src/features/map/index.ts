import { lazy } from "react";
import { defineFeature } from "../../core/panels";

export default defineFeature({
  panels: [
    {
      id: "map",
      title: "Map",
      slot: "main",
      group: "network",
      isDrawing: true,
      order: 20,
      component: lazy(() => import("./MapView")),
    },
  ],
});
