import { lazy } from "react";
import { defineFeature } from "../../core/panels";

export default defineFeature({
  panels: [
    {
      id: "constraints",
      title: "Constraints",
      slot: "main",
      group: "input",
      order: 50,
      component: lazy(() => import("./ConstraintsPanel")),
    },
  ],
});
