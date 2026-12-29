import { defineFeature } from "../../core/panels";
import { FileButtons } from "./FileButtons";
import { FirstSteps } from "./FirstSteps";

export default defineFeature({
  panels: [
    { id: "files", title: "Files", slot: "toolbar", order: 10, component: FileButtons },
    { id: "first-steps", title: "First steps", slot: "below-inputs", order: 5, component: FirstSteps },
  ],
});
