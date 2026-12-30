// The same as in src/core/theme.ts, but before the first picture, so that a dark page has no white flash.
{
  const theme = localStorage.getItem("gridduet theme");
  const isDark = theme === "dark" || (theme !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = isDark ? "dark" : "light";
}
