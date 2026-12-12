"use client";

import { useEffect, useState } from "react";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";

type Theme = "dark" | "light";

/** Runs before the page paints, so a light-theme reader never sees a dark flash. */
export const THEME_SCRIPT = `try{document.documentElement.dataset.theme=localStorage.getItem("theme")==="light"?"light":"dark"}catch(e){document.documentElement.dataset.theme="dark"}`;

/** Dark or light, remembered in this browser. The theme in use stays pressed. */
export function ThemeSwitch() {
  const [theme, setTheme] = useState<Theme>("dark");
  useEffect(() => setTheme(document.documentElement.dataset.theme === "light" ? "light" : "dark"), []);

  function use(next: Theme) {
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("theme", next);
    } catch {}
    setTheme(next);
  }

  return (
    <ToggleGroup
      aria-label="Theme"
      size="sm"
      spacing={0}
      value={[theme]}
      onValueChange={(value: string[]) => {
        const next = value[0];
        if (next === "dark" || next === "light") use(next);
      }}
    >
      <ToggleGroupItem value="dark">Dark</ToggleGroupItem>
      <ToggleGroupItem value="light">Light</ToggleGroupItem>
    </ToggleGroup>
  );
}
