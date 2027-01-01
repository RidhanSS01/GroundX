// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  applyTheme, readPreference, resolveTheme, THEME_BOOT_SCRIPT, THEME_KEY, toggledPreference, writePreference,
} from "./theme";

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
});

describe("storage", () => {
  it("round-trips light and dark; system clears the stored choice", () => {
    expect(readPreference()).toBe("system");
    expect(writePreference("light")).toBe(true);
    expect(localStorage.getItem(THEME_KEY)).toBe("light");
    expect(readPreference()).toBe("light");
    writePreference("dark");
    expect(readPreference()).toBe("dark");
    writePreference("system");
    expect(localStorage.getItem(THEME_KEY)).toBeNull();
    expect(readPreference()).toBe("system");
  });

  it("ignores a corrupted stored value", () => {
    localStorage.setItem(THEME_KEY, "purple");
    expect(readPreference()).toBe("system");
  });

  it("does not throw when reading localStorage fails (private mode, blocked site data)", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new DOMException("denied", "SecurityError"); });
    expect(() => readPreference()).not.toThrow();
    expect(readPreference()).toBe("system");
  });

  it("does not throw when writing fails (quota, disabled storage) and reports it", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("full", "QuotaExceededError"); });
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => { throw new DOMException("denied", "SecurityError"); });
    expect(writePreference("dark")).toBe(false);
    expect(writePreference("system")).toBe(false);
  });

  it("copes with no storage at all", () => {
    expect(readPreference(null)).toBe("system");
    expect(writePreference("dark", null)).toBe(false);
  });
});

describe("applying", () => {
  it("sets data-theme for an explicit choice and removes it for system", () => {
    applyTheme("light");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    applyTheme("dark");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    applyTheme("system");
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  });

  it("resolves system from the OS preference and toggles to the opposite", () => {
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("system", false)).toBe("light");
    expect(resolveTheme("light", true)).toBe("light");
    expect(toggledPreference("system", true)).toBe("light");
    expect(toggledPreference("system", false)).toBe("dark");
    expect(toggledPreference("dark", false)).toBe("light");
    expect(toggledPreference("light", true)).toBe("dark");
  });
});

describe("boot script (runs before first paint)", () => {
  it("applies a stored choice", () => {
    localStorage.setItem(THEME_KEY, "light");
    new Function(THEME_BOOT_SCRIPT)();
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
  });

  it("does nothing for system and survives a throwing localStorage", () => {
    new Function(THEME_BOOT_SCRIPT)();
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    expect(() => new Function(THEME_BOOT_SCRIPT)()).not.toThrow();
  });
});
