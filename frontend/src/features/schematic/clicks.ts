import type { KeyboardEvent, MouseEvent } from "react";
import { refKey, type Element } from "../../core/catalogue";
import { areSelected, openMenu } from "../../core/menu";
import { act, deleteSelected, isChoosing, useStore } from "../../core/store";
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

/**
 * A click also puts the cursor on something, such as on what it takes out of the selection.
 * So the cursor counts only for someone who uses the keys.
 */
let usesKeys = true;
const setUsesKeys = (value: boolean) => () => void (usesKeys = value);
// data-agent: page
window.addEventListener("pointerdown", setUsesKeys(false), true);
// data-agent: page
window.addEventListener("keydown", ({ key }) => ["Tab", "Enter", " "].includes(key) && setUsesKeys(true)(), true);

/** Delete what has the cursor. If it is a part of the selection, that is all of the selection. */
function deleteThese(elements: Element[]) {
  const { session, draft, items: real } = useStore.getState();
  const known = new Set(real.map(refKey));
  const items = elements.flatMap(({ items }) => items).filter((item) => known.has(refKey(item)));
  // What the agent only proposes is not there yet.
  if (draft || items.length === 0) return;
  if (!usesKeys || (!isChoosing() && areSelected(items, session?.selection ?? []))) return void deleteSelected();
  pickDrawn(elements, false);
  void act("delete_components", { components: items.map(({ type, name }) => ({ type, name })) });
}

/** Keys for what has the cursor in the drawing. Enter and Space select it, like a click. */
export function onKeyOf(elements: Element[], event: KeyboardEvent) {
  const { target, key } = event;
  if (key === "Delete") deleteThese(elements);
  // A button does it by itself.
  else if ((key === "Enter" || key === " ") && !(target as HTMLElement).closest("button"))
    pickDrawn(elements, event.ctrlKey || event.metaKey);
  else return;
  // The keys of the page are for the selection, and those of the library move the cards.
  event.stopPropagation();
  event.preventDefault();
}

/** Always the same functions, or the library would render each card and branch with every change. */
export const CLICKS = {
  onNodeClick: (e: MouseEvent, node: CardNode) => pickDrawn([elementOf(node)], e.ctrlKey || e.metaKey),
  onNodeDoubleClick: (_: MouseEvent, node: CardNode) => openParts([elementOf(node)]),
  onNodeContextMenu: (e: MouseEvent, node: CardNode) => openMenuOf([elementOf(node)], e),
  onEdgeContextMenu: (e: MouseEvent, edge: BranchEdge) => openMenuOf([edge.data!.element], e),
  onEdgeClick: (e: MouseEvent, edge: BranchEdge) => pickDrawn([edge.data!.element], e.ctrlKey || e.metaKey),
  onEdgeDoubleClick: (_: MouseEvent, edge: BranchEdge) => openParts([edge.data!.element]),
};
