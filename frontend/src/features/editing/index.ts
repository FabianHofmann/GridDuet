import { lazy } from "react";
import { defineFeature } from "../../core/panels";
import { NewComponent } from "./NewComponent";
import { SelectionMenu } from "./SelectionMenu";
import { SeriesEditor } from "./SeriesEditor";

export default defineFeature({
  panels: [
    {
      id: "components",
      title: "Components",
      slot: "main",
      group: "prepare",
      order: 30,
      scope: { whole: "The table has all components of a type, with the selected ones marked" },
      component: lazy(() => import("./TableView")),
    },
    { id: "new-component", title: "New component", slot: "beside-views", order: 10, component: NewComponent },
    { id: "selection-menu", title: "Selection", slot: "overlay", order: 4, component: SelectionMenu },
    { id: "series", title: "Time series", slot: "overlay", order: 5, component: SeriesEditor },
  ],
});
