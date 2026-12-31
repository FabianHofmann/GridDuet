import { create } from "zustand";
import type { Group } from "./panels";

/** What the main area shows. Each group remembers its last panel. */
export interface Area {
  group: Group;
  open: Partial<Record<Group, string>>;
  /** The panel that draws the network, in *Prepare* and *Analyze*. */
  drawing: string | null;
  /** The drawing that suits the network. */
  usual: string | null;
  /** Whether the user or the agent has chosen another one, which then stays in all networks. */
  isChosen: boolean;
}

export const useArea = create<Area>(() => ({ group: "prepare", open: {}, drawing: null, usual: null, isChosen: false }));

/** Draw the network like this from now on. To go back to the usual drawing is no choice. */
export const chooseDrawing = (drawing: string) =>
  useArea.setState((now) =>
    now.drawing === drawing ? now : { drawing, isChosen: drawing !== now.usual },
  );

/** Another drawing suits what is shown now. */
export const setUsualDrawing = (usual: string | null) =>
  useArea.setState((now) => ({ usual, drawing: now.isChosen ? now.drawing : usual }));
