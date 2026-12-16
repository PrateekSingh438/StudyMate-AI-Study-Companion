"use client";
// Light/dark theme. Persists the choice in localStorage and toggles a `.dark`
// class on <html>. A tiny inline script in the root layout applies the saved
// theme before paint to avoid a flash.
import { createContext, useContext, useSyncExternalStore, useCallback } from "react";

type Theme = "light" | "dark";
const KEY = "studymate_theme";

const ThemeContext = createContext<{ theme: Theme; toggle: () => void } | null>(null);

function subscribe(notify: () => void) {
  const observer = new MutationObserver(notify);
  observer.observe(document.documentElement, { attributeFilter: ["class"] });
  return () => observer.disconnect();
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const theme = useSyncExternalStore<Theme>(
    subscribe,
    () => document.documentElement.classList.contains("dark") ? "dark" : "light",
    () => "light",
  );
  const toggle = useCallback(() => {
    const dark = document.documentElement.classList.toggle("dark");
    localStorage.setItem(KEY, dark ? "dark" : "light");
  }, []);

  return <ThemeContext.Provider value={{ theme, toggle }}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used within ThemeProvider");
  return ctx;
}

// Runs before React hydrates to set the theme class without a flash.
export const themeInitScript = `(function(){try{var t=localStorage.getItem('${KEY}');if(t==='dark')document.documentElement.classList.add('dark');}catch(e){}})();`;
