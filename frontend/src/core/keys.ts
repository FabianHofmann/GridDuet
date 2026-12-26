/**
 * Keys are written like `Mod+Shift+Z`. `Mod` is ⌘ on a Mac and Ctrl elsewhere. On a Mac,
 * Ctrl stays free, because it moves the cursor in fields and in the terminal there.
 */
export const isMac = /^(Mac|iP)/.test(globalThis.navigator?.platform ?? "");

type Press = Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey">;

/** Whether exactly these keys are pressed. */
export function isPressed(keys: string, event: Press, mac = isMac): boolean {
  const parts = keys.split("+");
  const key = parts.pop()!;
  const [mod, other] = mac ? [event.metaKey, event.ctrlKey] : [event.ctrlKey, event.metaKey];
  if (mod !== parts.includes("Mod") || other || event.altKey) return false;
  if (event.shiftKey !== parts.includes("Shift")) return false;
  // Some keyboards, such as the French one, need Shift for a digit.
  return event.key.toLowerCase() === key.toLowerCase() || event.code === `Digit${key}`;
}

const SIGNS: Record<string, string> = { Mod: "⌘", Shift: "⇧", Enter: "↩" };

/** The keys as they are printed on the keyboard. */
export const keyLabel = (keys: string, mac = isMac): string =>
  mac
    ? // Apple puts ⌘ last.
      keys.replace("Mod+Shift", "Shift+Mod").split("+").map((key) => SIGNS[key] ?? key).join("")
    : keys.replace("Mod", "Ctrl");

/** A hint for the title of a button, with its keys if it has some. */
export const withKeys = (title: string, keys: string | undefined) =>
  keys ? `${title} (${keyLabel(keys)})` : title;
