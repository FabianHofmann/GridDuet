import { useEffect } from "react";
import { allCommands } from "../core/commands";
import { isMac, isPressed } from "../core/keys";
import { isTyping } from "../ui/shortcuts";

/** Runs the command whose keys are pressed. */
function onKeyDown(event: KeyboardEvent) {
  if (event.isComposing || document.querySelector("dialog[open]")) return;
  const { target } = event;
  const inTerminal = target instanceof Element && target.closest(".xterm") !== null;
  // A shell needs Ctrl with a letter, but does not know Shift in addition.
  if (inTerminal && !isMac && !event.shiftKey) return;
  const command = allCommands().find(({ keys, notInFields }) =>
    keys?.some((k) => isPressed(k, event)) && !(notInFields && isTyping(event)),
  );
  if (!command) return;
  // Also if there is nothing to do, because the browser may use the same keys.
  event.preventDefault();
  event.stopPropagation();
  if (command.isDisabled || (event.repeat && !command.repeats)) return;
  const field = !inTerminal && isTyping(event) && target instanceof HTMLElement ? target : null;
  // Fields save what is typed when the cursor leaves them, as it does for a click on a button.
  field?.blur();
  command.run();
  if (document.activeElement === document.body) field?.focus();
}

export function useKeys() {
  useEffect(() => {
    // First of all, because the terminal and the drawings take keys as well.
    // data-agent: caller
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, []);
}
