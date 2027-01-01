export type ThemePreference = "system" | "light" | "dark";

export const THEME_KEY = "gx-theme";

/** localStorage can throw (private mode, blocked site data, previews), so every access is guarded. */
export function readPreference(storage: Pick<Storage, "getItem"> | null = safeStorage()): ThemePreference {
  try {
    const value = storage?.getItem(THEME_KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

export function writePreference(
  preference: ThemePreference,
  storage: Pick<Storage, "setItem" | "removeItem"> | null = safeStorage(),
): boolean {
  try {
    if (!storage) return false;
    if (preference === "system") storage.removeItem(THEME_KEY);
    else storage.setItem(THEME_KEY, preference);
    return true;
  } catch {
    return false;
  }
}

function safeStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** "system" removes the attribute so the OS preference (prefers-color-scheme) decides. */
export function applyTheme(preference: ThemePreference, root: HTMLElement = document.documentElement): void {
  if (preference === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", preference);
}

export function resolveTheme(preference: ThemePreference, systemDark: boolean): "light" | "dark" {
  return preference === "system" ? (systemDark ? "dark" : "light") : preference;
}

export function toggledPreference(preference: ThemePreference, systemDark: boolean): ThemePreference {
  return resolveTheme(preference, systemDark) === "dark" ? "light" : "dark";
}

/** Inline script that applies a stored choice before first paint (no flash of the wrong theme). */
export const THEME_BOOT_SCRIPT = `try{var t=localStorage.getItem(${JSON.stringify(THEME_KEY)});if(t==="light"||t==="dark")document.documentElement.setAttribute("data-theme",t)}catch(e){}`;
