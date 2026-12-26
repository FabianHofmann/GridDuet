import type { KeyboardEvent } from "react";

const LINES = "input[type=search], .toggle, .item";

/**
 * Up and Down go from line to line. Right opens what is below a line, and Left folds it.
 * Enter does what a click does, also with Ctrl.
 */
export function moveInList(event: KeyboardEvent<HTMLElement>) {
  const { target, currentTarget, key } = event;
  if (!(target instanceof HTMLElement) || !target.matches(LINES)) return;
  if (key === "Enter" && (event.ctrlKey || event.metaKey) && !target.matches("input")) {
    // Browsers do not click for these keys.
    event.preventDefault();
    if (!event.repeat) target.dispatchEvent(new MouseEvent("click", { bubbles: true, ctrlKey: true }));
    return;
  }
  if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
  if (key === "ArrowDown" || key === "ArrowUp") {
    const lines = [...currentTarget.querySelectorAll<HTMLElement>(LINES)];
    lines[lines.indexOf(target) + (key === "ArrowDown" ? 1 : -1)]?.focus();
    event.preventDefault();
  }
  // In the field, these move the cursor.
  if ((key !== "ArrowRight" && key !== "ArrowLeft") || target.matches("input")) return;
  const opener = target.matches(".toggle")
    ? target
    : target.parentElement?.querySelector<HTMLButtonElement>(":scope > .open:enabled");
  if (opener?.getAttribute("aria-expanded") === String(key === "ArrowLeft")) opener.click();
  event.preventDefault();
}
