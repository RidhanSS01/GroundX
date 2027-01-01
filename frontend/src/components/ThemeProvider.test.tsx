// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ThemeProvider, { useTheme } from "./ThemeProvider";

function Probe() {
  const { preference, resolved, toggle, setPreference } = useTheme();
  return (
    <div>
      <span data-testid="state">{preference}/{resolved}</span>
      <button onClick={toggle}>toggle</button>
      <button onClick={() => setPreference("system")}>system</button>
    </div>
  );
}

function renderProbe(systemDark: boolean) {
  window.matchMedia = ((q: string) => ({
    matches: q.includes("dark") ? systemDark : false, media: q, addEventListener() {}, removeEventListener() {},
    addListener() {}, removeListener() {}, dispatchEvent: () => false, onchange: null,
  })) as unknown as typeof window.matchMedia;
  return render(<ThemeProvider><Probe /></ThemeProvider>);
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
});

describe("ThemeProvider", () => {
  it("follows the OS by default", () => {
    renderProbe(true);
    expect(screen.getByTestId("state")).toHaveTextContent("system/dark");
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  });

  it("toggles to the opposite of the resolved theme and stores the choice", async () => {
    renderProbe(true);
    await userEvent.click(screen.getByText("toggle"));
    expect(screen.getByTestId("state")).toHaveTextContent("light/light");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(localStorage.getItem("gx-theme")).toBe("light");
    await userEvent.click(screen.getByText("toggle"));
    expect(screen.getByTestId("state")).toHaveTextContent("dark/dark");
    expect(localStorage.getItem("gx-theme")).toBe("dark");
  });

  it("returning to system clears the stored choice", async () => {
    renderProbe(false);
    await userEvent.click(screen.getByText("toggle"));
    await userEvent.click(screen.getByText("system"));
    expect(localStorage.getItem("gx-theme")).toBeNull();
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  });

  it("still toggles for this visit when localStorage throws on every call", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => { throw new Error("blocked"); });
    renderProbe(true);
    expect(screen.getByTestId("state")).toHaveTextContent("system/dark");
    await userEvent.click(screen.getByText("toggle"));
    expect(screen.getByTestId("state")).toHaveTextContent("light/light");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
  });
});
