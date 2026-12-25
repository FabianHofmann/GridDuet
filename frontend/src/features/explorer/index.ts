import { defineFeature } from "../../core/panels";
import { Explorer } from "./Explorer";

export default defineFeature({
  panels: [{ id: "explorer", title: "Components", slot: "left", order: 10, component: Explorer }],
});
