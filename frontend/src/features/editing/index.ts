import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { Inspector } from "./Inspector";
import { SeriesEditor } from "./SeriesEditor";

export default defineFeature({
  panels: [
    {
      id: "inspector",
      title: "Properties",
      slot: "right",
      order: 10,
      keys: "Mod+E",
      takesFocus: true,
      component: Inspector,
    },
    {
      id: "components",
      title: "Components",
      slot: "main",
      group: "input",
      order: 30,
      component: lazy(() => import("./TableView")),
    },
    { id: "series", title: "Time series", slot: "overlay", order: 5, component: SeriesEditor },
  ],
});
