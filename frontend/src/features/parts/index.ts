import { defineFeature } from "../../core/panels";
import { PartsBar } from "./PartsBar";
import { PartsDialog } from "./PartsDialog";

export default defineFeature({
  panels: [
    { id: "parts-setup", title: "Scenarios", slot: "toolbar", order: 15, component: PartsDialog },
    { id: "parts", title: "Scenario", slot: "main-header", order: 5, component: PartsBar },
  ],
});
