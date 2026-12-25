import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { CompositeDialogs } from "./CompositeDialogs";
import { SelectedComposite } from "./SelectedComposite";

export default defineFeature({
  panels: [
    {
      id: "composites",
      title: "Composites",
      slot: "main",
      group: "input",
      order: 40,
      component: lazy(() => import("./CompositesView")),
    },
    { id: "selected-composite", title: "Composite", slot: "above-selected", order: 10, component: SelectedComposite },
    { id: "composite-dialogs", title: "Composites", slot: "overlay", order: 10, component: CompositeDialogs },
  ],
});
