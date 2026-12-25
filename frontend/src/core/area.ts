import { create } from "zustand";
import type { Group } from "./panels";

/** What the main area shows. Each group remembers its last panel. */
export interface Area {
  group: Group;
  open: Partial<Record<Group, string>>;
  /** The panel that draws the network, in both groups. */
  drawing: string | null;
}

export const useArea = create<Area>(() => ({ group: "input", open: {}, drawing: null }));
