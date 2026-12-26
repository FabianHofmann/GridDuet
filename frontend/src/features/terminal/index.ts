import { lazy } from "react";
import { defineFeature } from "../../core/panels";

export default defineFeature({
  panels: [
    {
      id: "terminal",
      title: "Terminal",
      slot: "bottom",
      order: 30,
      component: lazy(() => import("./TerminalPanel")),
      keepAlive: true,
      takesFocus: true,
    },
  ],
});
