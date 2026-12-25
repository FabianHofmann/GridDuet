import { defineFeature } from "../../core/panels";
import { Explorer } from "./Explorer";

export default defineFeature({
  panels: [
    { id: "explorer", title: "Groups and components", slot: "left", order: 10, component: Explorer },
  ],
});
