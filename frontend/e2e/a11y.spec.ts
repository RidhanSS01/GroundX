import { expect, test, type BrowserContext } from "@playwright/test";
import { admin, ask, answered, loginViaApi, noHorizontalScroll, seriousAxeViolations, stack, student, setTheme } from "./helpers";

// Every page, in both themes, must have no serious or critical axe violations (including colour
// contrast, which only a real browser can measure), and at 390 px must not scroll sideways.

type Who = "guest" | "student" | "admin";
interface Target { name: string; path: string | (() => string); who: Who; ready?: (page: import("@playwright/test").Page) => Promise<void>; }

let conversationPath = "";

const TARGETS: Target[] = [
  { name: "landing", path: "/", who: "guest", ready: async (p) => { await expect(p.getByRole("region", { name: "Measured results" })).toBeVisible(); } },
  { name: "library", path: "/library", who: "guest", ready: async (p) => { await expect(p.getByRole("heading", { name: "Documents" })).toBeVisible(); } },
  { name: "library document", path: "/library/databases/indexing", who: "guest", ready: async (p) => { await expect(p.getByRole("heading", { name: "Database Indexing", level: 1 })).toBeVisible(); } },
  { name: "sign in", path: "/login", who: "guest" },
  { name: "sign up", path: "/signup", who: "guest" },
  { name: "reset password", path: "/reset-password?token=abc", who: "guest" },
  { name: "verify email", path: "/verify-email?token=abc", who: "guest" },
  { name: "404", path: "/this-page-does-not-exist", who: "guest", ready: async (p) => { await expect(p.getByRole("heading", { name: "This page does not exist." })).toBeVisible(); } },
  { name: "chat (empty)", path: "/chat", who: "student", ready: async (p) => { await expect(p.getByText("What do you want to study?")).toBeVisible(); } },
  { name: "chat (conversation)", path: () => conversationPath, who: "student", ready: async (p) => { await expect(p.getByText("GroundX · grounded in").first()).toBeVisible(); } },
  { name: "account", path: "/account", who: "student", ready: async (p) => { await expect(p.getByRole("heading", { name: "Sessions" })).toBeVisible(); await expect(p.getByText("Used today")).toBeVisible(); } },
  { name: "admin", path: "/admin", who: "admin", ready: async (p) => { await expect(p.getByRole("table", { name: "Users" })).toBeVisible(); await expect(p.getByRole("table", { name: "Provider health" })).toBeVisible(); } },
];

async function contextFor(browser: import("@playwright/test").Browser, who: Who, theme: "dark" | "light", viewport: { width: number; height: number }, n: number): Promise<BrowserContext> {
  const context = await browser.newContext({ viewport, colorScheme: theme });
  await setTheme(context, theme);
  if (who === "student") { const s = student(n); await loginViaApi(context, s.email, s.password); }
  if (who === "admin") await loginViaApi(context, admin().email, admin().password);
  return context;
}

for (const theme of ["dark", "light"] as const) {
  test.describe(`accessibility, ${theme} theme`, () => {
    test.beforeAll(async ({ browser }) => {
      // one saved conversation to look at
      const context = await contextFor(browser, "student", theme, { width: 1280, height: 900 }, theme === "dark" ? 10 : 1);
      const page = await context.newPage();
      await page.goto(`${stack().web}/chat`);
      await ask(page, "How does Bellman-Ford handle negative edge weights?");
      await answered(page);
      await page.waitForURL(/\/chat\/[0-9a-f]{32}$/);
      conversationPath = new URL(page.url()).pathname;
      await context.close();
    });

    for (const target of TARGETS) {
      test(`${target.name}: no serious or critical axe violations`, async ({ browser }) => {
        const context = await contextFor(browser, target.who, theme, { width: 1280, height: 900 }, theme === "dark" ? 10 : 1);
        const page = await context.newPage();
        const path = typeof target.path === "function" ? target.path() : target.path;
        await page.goto(`${stack().web}${path}`);
        await target.ready?.(page);
        if (target.name === "chat (conversation)") await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        expect(await seriousAxeViolations(page)).toEqual([]);
        await context.close();
      });

      test(`${target.name}: no horizontal scroll at 390 px`, async ({ browser }) => {
        const context = await contextFor(browser, target.who, theme, { width: 390, height: 844 }, theme === "dark" ? 10 : 1);
        const page = await context.newPage();
        const path = typeof target.path === "function" ? target.path() : target.path;
        await page.goto(`${stack().web}${path}`);
        await target.ready?.(page);
        await noHorizontalScroll(page);
        await context.close();
      });
    }
  });
}
