"use client";

import { useId, useSyncExternalStore } from "react";
import { themeKey, themes, type Theme } from "@/lib/theme";

const changed = "finfetch-theme-change";
const themeLabels: Record<Theme, string> = {
  system: "System",
  light: "Light",
  dark: "Dark",
};

function applyTheme(theme: Theme) {
  const root = document.documentElement;
  if (theme === "system") {
    delete root.dataset.theme;
  } else {
    root.dataset.theme = theme;
  }
}

function subscribe(onChange: () => void) {
  function syncAcrossTabs(event: StorageEvent) {
    if (event.storageArea !== window.localStorage) return;
    if (event.key !== themeKey && event.key !== null) return;
    applyTheme(
      event.newValue === "light" || event.newValue === "dark"
        ? event.newValue
        : "system",
    );
    onChange();
  }

  window.addEventListener(changed, onChange);
  window.addEventListener("storage", syncAcrossTabs);
  return () => {
    window.removeEventListener(changed, onChange);
    window.removeEventListener("storage", syncAcrossTabs);
  };
}

function readTheme(): Theme {
  const theme = document.documentElement.dataset.theme;
  return theme === "light" || theme === "dark" ? theme : "system";
}

export function selectTheme(theme: Theme) {
  applyTheme(theme);
  try {
    window.localStorage.setItem(themeKey, theme);
  } catch {
    // An explicit choice still applies in this tab.
  }
  window.dispatchEvent(new Event(changed));
}

export function ThemeOptions({
  value,
  onChange,
}: { value?: Theme; onChange?: (theme: Theme) => void } = {}) {
  const id = useId();
  const deviceTheme = useSyncExternalStore(
    subscribe,
    readTheme,
    () => "system",
  );
  const selected = value ?? deviceTheme;

  return (
    <fieldset className="min-w-0">
      <legend className="secondary-text mb-2 text-[0.8125rem] leading-[1.125rem]">
        Theme
      </legend>
      <div className="grid grid-cols-3 gap-1">
        {themes.map((theme) => (
          <label
            className="control selectable-control gap-1 px-1 text-[0.8125rem]"
            key={theme}
          >
            <input
              className="sr-only"
              type="radio"
              name={id}
              value={theme}
              checked={selected === theme}
              onChange={() => (onChange ?? selectTheme)(theme)}
            />
            {selected === theme && <span aria-hidden="true">✓</span>}
            {themeLabels[theme]}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
