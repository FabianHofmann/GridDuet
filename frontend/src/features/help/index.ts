import { defineFeature } from "../../core/panels";
import { Help } from "./Help";

export default defineFeature({
  panels: [{ id: "help", title: "Help", slot: "toolbar", order: 25, component: Help }],
});
