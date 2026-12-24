import { defineFeature } from "../../core/panels";
import { FileButtons } from "./FileButtons";

export default defineFeature({
  panels: [{ id: "files", title: "Files", slot: "toolbar", order: 10, component: FileButtons }],
});
