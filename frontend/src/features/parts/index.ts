import { defineFeature } from "../../core/panels";
import { CasesBlock } from "./CasesBlock";

export default defineFeature({
  panels: [
    { id: "cases", title: "Cases", slot: "left", order: 5, component: CasesBlock },
  ],
});
