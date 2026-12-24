import { defineFeature } from "../../core/panels";
import { Confirmation } from "./Confirmation";
import { Log } from "./Log";
import { UndoButton } from "./UndoButton";

export default defineFeature({
  panels: [
    { id: "undo", title: "Undo", slot: "toolbar", order: 20, component: UndoButton },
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
