import { lazy } from "react";
import { defineFeature } from "../../core/panels";

export default defineFeature({
  panels: [
    {
      id: "schematic",
      title: "Schematic",
      slot: "main",
      group: "prepare",
      isDrawing: true,
      order: 20,
      component: lazy(() => import("./Schematic")),
    },
  ],
});
