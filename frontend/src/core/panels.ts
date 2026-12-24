import type { ComponentType as ReactComponent } from "react";

/**
 * Where the shell shows a panel. Panels in `main`, `bottom` and `right` get a tab each.
 * The others are always visible, side by side.
 */
export type Slot =
  | "toolbar"
  | "left"
  | "main"
  | "main-status"
  | "main-header"
  | "main-footer"
  | "right"
  | "bottom"
  | "bottom-status"
  | "overlay";

export interface Panel {
  id: string;
  title: string;
  slot: Slot;
  /** Position within the slot, lowest first. */
  order: number;
  /** Wrap it in `lazy` to load its code only when it is shown. */
  component: ReactComponent<{ visible: boolean }>;
  /** Keep a `bottom` panel alive while another tab is open. It must hide itself. */
  keepAlive?: boolean;
  /** A `main` panel that needs space: the bottom panel folds while it is open. */
  isWide?: boolean;
}

/** The default export of `features/<name>/index.ts`. */
export interface Feature {
  panels: Panel[];
}

export const defineFeature = (feature: Feature) => feature;
