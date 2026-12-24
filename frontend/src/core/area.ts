import { create } from "zustand";
import type { Group } from "./panels";

/** What the main area shows. Each group remembers its last panel. */
export interface Area {
  group: Group;
  open: Partial<Record<Group, string>>;
  /** The panel that draws the network where a view of the results needs one. */
  drawing: string | null;
}

export const useArea = create<Area>(() => ({ group: "network", open: {}, drawing: null }));
