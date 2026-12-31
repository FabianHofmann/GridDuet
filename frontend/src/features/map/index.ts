import { lazy } from "react";
import { defineFeature } from "../../core/panels";

export default defineFeature({
  panels: [
    {
      id: "map",
      title: "Map",
      slot: "main",
      group: "prepare",
      isDrawing: true,
      needsCoordinates: true,
      order: 10,
      component: lazy(() => import("./MapView")),
    },
  ],
});
