import { defineFeature } from "../../core/panels";
import { Confirmation } from "./Confirmation";
import { Log } from "./Log";
import { UndoButtons } from "./UndoButtons";

export default defineFeature({
  panels: [
    { id: "undo", title: "Undo", slot: "toolbar", order: 20, component: UndoButtons },
    { id: "log", title: "Log", slot: "bottom", order: 10, component: Log },
    {
      id: "confirmation",
      title: "Confirmation",
      slot: "overlay",
      order: 10,
      component: Confirmation,
    },
  ],
});
