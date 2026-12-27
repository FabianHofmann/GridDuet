import { defineFeature } from "../../core/panels";
import { ImportShapes } from "./ImportShapes";

export default defineFeature({
  panels: [{ id: "import-shapes", title: "Import shapes", slot: "overlay", order: 6, component: ImportShapes }],
});
