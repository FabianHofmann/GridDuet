import type { MouseEvent } from "react";
import type { Element } from "../../core/catalogue";
import { openMenu } from "../../core/menu";
import { pickDrawn } from "../../core/draft";
import { openComposite } from "../../core/drawn";
import { type BranchEdge, type CardNode, elementOf } from "./network";

export const onlyComposite = (elements: Element[]) =>
  elements.length === 1 && elements[0]!.type === "Composite";

/** Show the parts of a composite that was clicked twice. */
export const openParts = (elements: Element[]) => {
  if (onlyComposite(elements)) openComposite(elements[0]!.name, true);
};

export const openMenuOf = (elements: Element[], event: MouseEvent) =>
  openMenu(event, elements.flatMap(({ items }) => items), () => pickDrawn(elements, false));

/** Always the same functions, or the library would render each card and branch with every change. */
export const CLICKS = {
  onNodeClick: (e: MouseEvent, node: CardNode) => pickDrawn([elementOf(node)], e.ctrlKey || e.metaKey),
  onNodeDoubleClick: (_: MouseEvent, node: CardNode) => openParts([elementOf(node)]),
  onNodeContextMenu: (e: MouseEvent, node: CardNode) => openMenuOf([elementOf(node)], e),
  onEdgeContextMenu: (e: MouseEvent, edge: BranchEdge) => openMenuOf([edge.data!.element], e),
  onEdgeClick: (e: MouseEvent, edge: BranchEdge) => pickDrawn([edge.data!.element], e.ctrlKey || e.metaKey),
  onEdgeDoubleClick: (_: MouseEvent, edge: BranchEdge) => openParts([edge.data!.element]),
};
