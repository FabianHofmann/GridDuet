import type { ComponentType as ReactComponent } from "react";

/**
 * Where the shell shows a panel. Panels in `main` and `bottom` get a tab each. The others are
 * visible, side by side: `main-status` where the network is drawn with its results,
 * `below-inputs` under the drawing in *Prepare*, `no-results` instead of the results while there
 * are none, and the rest always. `right` is the agent, and `beside-views` takes room from the
 * main area when it shows something.
 */
export type Slot =
  | "toolbar"
  | "left"
  | "main"
  | "main-status"
  | "main-header"
  | "main-footer"
  | "below-inputs"
  | "no-results"
  | "right"
  | "beside-views"
  | "bottom"
  | "bottom-status"
  | "overlay";

/** The areas of `main`: what goes into the optimization, what comes out, and what to tell others about it. */
export type Group = "prepare" | "analyze" | "report";

export interface PanelProps {
  visible: boolean;
  /** Set for a drawing of the network that also shows the results. */
  withResults?: boolean;
}

export interface Panel {
  id: string;
  title: string;
  slot: Slot;
  /** Position within the slot, lowest first. */
  order: number;
  /** Wrap it in `lazy` to load its code only when it is shown. */
  component: ReactComponent<PanelProps>;
  /** Keys that open it, such as `Mod+I`. The tabs of `main` have numbers. */
  keys?: string;
  /** A tab of `main` that gets no number, so that the keys of the others stay as they are. */
  hasNoNumber?: boolean;
  /** It calls `useFocusRequest` to say where the cursor goes when keys open it. Else that is its tab. */
  takesFocus?: boolean;
  /** Keep a `bottom` panel alive while another tab is open. It must hide itself. */
  keepAlive?: boolean;
  /** Where a `main` panel belongs. */
  group?: Group;
  /** A `main` panel that draws the network. It can show the results, too. All of these share a tab. */
  isDrawing?: boolean;
  /** A drawing that shows only buses with coordinates in degrees. */
  needsCoordinates?: boolean;
  /** A `main` panel that needs the network above it, drawn with the results. */
  hasDrawing?: boolean;
  /**
   * What a `main` panel shows of the selection. By default it follows it. The charts keep what
   * they show when one selects in them. With a text, it does not follow, and the text says so.
   */
  scope?: "charts" | { whole: string };
  /** An `analyze` panel that also shows something before the first run. */
  worksWithoutResults?: boolean;
}

/** The default export of `features/<name>/index.ts`. */
export interface Feature {
  panels: Panel[];
}

export const defineFeature = (feature: Feature) => feature;
