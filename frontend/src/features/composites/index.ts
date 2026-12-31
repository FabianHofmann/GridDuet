import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { CompositeDialogs } from "./CompositeDialogs";

export default defineFeature({
  panels: [
    {
      id: "composites",
      title: "Composites",
      slot: "main",
      group: "prepare",
      order: 40,
      scope: { whole: "Lists all composites" },
      component: lazy(() => import("./CompositesView")),
    },
    { id: "composite-dialogs", title: "Composites", slot: "overlay", order: 10, component: CompositeDialogs },
  ],
});
