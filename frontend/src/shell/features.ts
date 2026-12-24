import type { Feature, Panel, Slot } from "../core/panels";

const modules = import.meta.glob<{ default: Feature }>("../features/*/index.ts", {
  eager: true,
});
const panels = Object.values(modules)
  .flatMap((module) => module.default.panels)
  .sort((a, b) => a.order - b.order);

export const panelsIn = (slot: Slot): Panel[] => panels.filter((panel) => panel.slot === slot);
