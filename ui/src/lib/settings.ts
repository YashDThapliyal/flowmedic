// UI settings kept in localStorage: color theme and the agent avatar (Pip or a plain status dot).
import { useEffect, useState } from "react";

export type Theme = "system" | "light" | "dark";
export type AvatarMode = "on" | "focus";

function read<T extends string>(key: string, fallback: T): T {
  try {
    return (localStorage.getItem(key) as T) || fallback;
  } catch {
    return fallback;
  }
}

export function applyTheme(theme: Theme) {
  const dark = theme === "dark" || (theme === "system" && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function useSetting<T extends string>(key: string, fallback: T): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(() => read(key, fallback));
  useEffect(() => {
    try { localStorage.setItem(key, value); } catch { /* private mode */ }
    if (key === "fm.theme") applyTheme(value as Theme);
  }, [key, value]);
  return [value, setValue];
}

/** True while the window has focus: animations pause when the tab or window is not focused. */
export function useWindowFocus(): boolean {
  const [focused, setFocused] = useState(() => (typeof document === "undefined" ? true : document.hasFocus()));
  useEffect(() => {
    const on = () => setFocused(true);
    const off = () => setFocused(false);
    window.addEventListener("focus", on);
    window.addEventListener("blur", off);
    document.addEventListener("visibilitychange", () => setFocused(!document.hidden && document.hasFocus()));
    return () => { window.removeEventListener("focus", on); window.removeEventListener("blur", off); };
  }, []);
  return focused;
}
