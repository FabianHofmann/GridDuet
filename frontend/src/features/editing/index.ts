import { defineFeature } from "../../core/panels";
import { Explorer } from "./Explorer";
import { Inspector } from "./Inspector";

export default defineFeature({
  panels: [
    { id: "explorer", title: "Components", slot: "left", order: 10, component: Explorer },
    { id: "inspector", title: "Inspector", slot: "right", order: 10, component: Inspector },
  ],
});
