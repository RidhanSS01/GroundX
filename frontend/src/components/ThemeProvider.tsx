"use client";

import { createContext, useCallback, useContext, useMemo, useSyncExternalStore } from "react";
import {
  applyTheme, readPreference, resolveTheme, toggledPreference, writePreference, type ThemePreference,
} from "@/lib/theme";

interface ThemeState {
  preference: ThemePreference;
  resolved: "light" | "dark";
  setPreference: (p: ThemePreference) => void;
  toggle: () => void;
}

const ThemeContext = createContext<ThemeState | null>(null);

const listeners = new Set<() => void>();
function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

const DARK_QUERY = "(prefers-color-scheme: dark)";
function subscribeSystem(listener: () => void) {
  const mq = window.matchMedia(DARK_QUERY);
  mq.addEventListener("change", listener);
  return () => mq.removeEventListener("change", listener);
}

// Held in memory too, so the choice still applies for this visit when storage is unavailable.
let memoryPreference: ThemePreference | null = null;

function getPreference(): ThemePreference {
  return memoryPreference ?? readPreference();
}

export function useTheme(): ThemeState {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside <ThemeProvider>");
  return ctx;
}

export default function ThemeProvider({ children }: { children: React.ReactNode }) {
  const preference = useSyncExternalStore(subscribe, getPreference, () => "system" as ThemePreference);
  const systemDark = useSyncExternalStore(
    subscribeSystem, () => window.matchMedia(DARK_QUERY).matches, () => true,
  );

  const setPreference = useCallback((next: ThemePreference) => {
    memoryPreference = next;
    writePreference(next);
    applyTheme(next);
    listeners.forEach((l) => l());
  }, []);

  const toggle = useCallback(() => {
    setPreference(toggledPreference(getPreference(), window.matchMedia(DARK_QUERY).matches));
  }, [setPreference]);

  const value = useMemo(
    () => ({ preference, resolved: resolveTheme(preference, systemDark), setPreference, toggle }),
    [preference, systemDark, setPreference, toggle],
  );
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}
