import { flushSync } from "react-dom";
import { create } from "zustand";
import { choosePalette } from "./colors";
import type { SetThemeArgs } from "./generated";

export type Theme = SetThemeArgs["theme"];
/** public/theme.js reads it as well, before the page starts. */
const KEY = "gridduet theme";
const system = window.matchMedia("(prefers-color-scheme: dark)");

function chosen(): Theme {
  const kept = localStorage.getItem(KEY);
  return kept === "light" || kept === "dark" ? kept : "system";
}
const isDarkWith = (theme: Theme) => (theme === "system" ? system.matches : theme === "dark");

function apply(isDark: boolean) {
  choosePalette(isDark);
  document.documentElement.dataset.theme = isDark ? "dark" : "light";
  return isDark;
}

/** The look that the user has chosen, which stays in this browser, and whether the page is dark now. */
export const useTheme = create<{ theme: Theme; isDark: boolean }>(() => {
  const theme = chosen();
  return { theme, isDark: apply(isDarkWith(theme)) };
});

export function setTheme(theme: Theme) {
  localStorage.setItem(KEY, theme);
  useTheme.setState({ theme, isDark: apply(isDarkWith(theme)) });
}

// data-agent: set_theme.theme
system.addEventListener("change", () => {
  const { theme } = useTheme.getState();
  useTheme.setState({ isDark: apply(isDarkWith(theme)) });
});

/** Do something while the page is light, such as to copy it for paper. Nobody sees the change. */
export function whileLight<T>(does: () => T): T {
  if (!useTheme.getState().isDark) return does();
  const show = (isDark: boolean) => flushSync(() => useTheme.setState({ isDark: apply(isDark) }));
  show(false);
  try {
    return does();
  } finally {
    show(true);
  }
}
