import { lazy } from "react";
import { defineFeature } from "../../core/panels";

export default defineFeature({
  panels: [
    {
      id: "map",
      title: "Map",
      slot: "main",
      order: 20,
      component: lazy(() => import("./MapView")),
    },
  ],
});
