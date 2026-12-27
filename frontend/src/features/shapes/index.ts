import { defineFeature } from "../../core/panels";
import { CreateAreas } from "./CreateAreas";
import { ImportShapes } from "./ImportShapes";

export default defineFeature({
  panels: [
    { id: "import-shapes", title: "Import shapes", slot: "overlay", order: 6, component: ImportShapes },
    { id: "create-areas", title: "Create areas around the buses", slot: "overlay", order: 7, component: CreateAreas },
  ],
});
