export const themeKey = "finfetch-theme";
export const themes = ["system", "light", "dark"] as const;
export type Theme = (typeof themes)[number];

// Apply a validated override before first paint. CSS handles System and the
// fallback when browser storage is unavailable.
export const initializeTheme = `try {
  const theme = localStorage.getItem("${themeKey}");
  if (theme === "light" || theme === "dark") {
    document.documentElement.dataset.theme = theme;
  }
} catch {}`;
