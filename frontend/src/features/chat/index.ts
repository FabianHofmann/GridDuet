import { lazy } from "react";
import { defineFeature } from "../../core/panels";

export default defineFeature({
  panels: [
    {
      id: "agent",
      title: "Agent",
      slot: "right",
      order: 20,
      keys: "Mod+I",
      takesFocus: true,
      component: lazy(() => import("./ChatPanel")),
    },
  ],
});
