import { defineFeature } from "../../core/panels";
import { ThemeChoice } from "./ThemeChoice";

export default defineFeature({
  panels: [{ id: "theme", title: "Light or dark", slot: "toolbar", order: 24, component: ThemeChoice }],
});
