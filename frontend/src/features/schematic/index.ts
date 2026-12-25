import { lazy } from "react";
import { defineFeature } from "../../core/panels";

export default defineFeature({
  panels: [
    {
      id: "schematic",
      title: "Schematic",
      slot: "main",
      group: "input",
      isDrawing: true,
      order: 10,
      component: lazy(() => import("./Schematic")),
    },
  ],
});
