import { useEffect } from "react";

const TYPING =
  "input:not([type=checkbox]):not([type=range]), textarea, select, dialog, .xterm, [contenteditable]";

/** A table cell has the cursor all the time. Ctrl+Z belongs to it only once it is changed. */
const isUnchangedCell = (target: Element) =>
  target instanceof HTMLInputElement &&
  target.dataset.cell !== undefined &&
  target.value === target.defaultValue;

/** Call a function for keys that are not meant for a field, a dialog or the terminal. */
export function useShortcut(handle: (event: KeyboardEvent) => void) {
  useEffect(() => {
    const listen = (event: KeyboardEvent) => {
      const { target, ctrlKey, metaKey } = event;
      const isTyping =
        target instanceof Element &&
        target.closest(TYPING) &&
        !((ctrlKey || metaKey) && isUnchangedCell(target));
      if (!isTyping && !document.querySelector("dialog[open]")) handle(event);
    };
    // data-agent: caller
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  });
}
