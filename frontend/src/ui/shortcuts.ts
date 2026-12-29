import { useEffect } from "react";

const TYPING =
  "input:not([type=checkbox]):not([type=range]), textarea, select, dialog, .xterm, [contenteditable]";

/**
 * A table cell has the cursor all the time. Ctrl+Z belongs to it only once it is changed. A
 * list has nothing to undo, and neither has a field whose value was just applied.
 */
const hasNoChange = (target: Element) =>
  target instanceof HTMLSelectElement ||
  (target instanceof HTMLInputElement &&
    (target.dataset.applied === "true" || (target.dataset.cell !== undefined && target.value === target.defaultValue)));

/** Whether a key is meant for a field, a dialog or the terminal. */
export const isTyping = ({ target, ctrlKey, metaKey }: KeyboardEvent): boolean =>
  target instanceof Element &&
  target.closest(TYPING) !== null &&
  !((ctrlKey || metaKey) && hasNoChange(target));

/**
 * Call a function for keys that are not meant for something else. Keys that a user has to
 * know belong to a command instead, see `core/commands.ts`.
 */
export function useShortcut(handle: (event: KeyboardEvent) => void) {
  useEffect(() => {
    const listen = (event: KeyboardEvent) => {
      if (!isTyping(event) && !document.querySelector("dialog[open]")) handle(event);
    };
    // data-agent: caller
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  });
}
