"use client";

import { useEffect, useState } from "react";

type Theme = "dark" | "light";

/** Runs before the page paints, so a light-theme reader never sees a dark flash. */
export const THEME_SCRIPT = `try{document.documentElement.dataset.theme=localStorage.getItem("theme")==="light"?"light":"dark"}catch(e){document.documentElement.dataset.theme="dark"}`;

/** A two-position switch between the dark and light themes, remembered in this browser. */
export function ThemeSwitch() {
  const [theme, setTheme] = useState<Theme>("dark");
  useEffect(() => setTheme(document.documentElement.dataset.theme === "light" ? "light" : "dark"), []);

  function flip() {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("theme", next);
    } catch {}
    setTheme(next);
  }

  return (
    <button
      type="button"
      className="theme-switch"
      role="switch"
      aria-checked={theme === "light"}
      aria-label="Light theme"
      onClick={flip}
    >
      <span data-on={theme === "dark" || undefined}>Dark</span>
      <span data-on={theme === "light" || undefined}>Light</span>
    </button>
  );
}
