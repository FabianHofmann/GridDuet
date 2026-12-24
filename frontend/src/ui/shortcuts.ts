import { useEffect } from "react";

const TYPING =
  "input:not([type=checkbox]):not([type=range]), textarea, select, dialog, .xterm, [contenteditable]";

/** Call a function for keys that are not meant for a field, a dialog or the terminal. */
export function useShortcut(handle: (event: KeyboardEvent) => void) {
  useEffect(() => {
    const listen = (event: KeyboardEvent) => {
      const isTyping = event.target instanceof Element && event.target.closest(TYPING);
      if (!isTyping && !document.querySelector("dialog[open]")) handle(event);
    };
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  });
}
