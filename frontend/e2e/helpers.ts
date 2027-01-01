import fs from "node:fs";
import path from "node:path";
import { AxeBuilder } from "@axe-core/playwright";
import { expect, type BrowserContext, type Page } from "@playwright/test";

export interface Stack {
  api: string;
  web: string;
  db: string;
  collection: string;
  kbDir: string;
  seed: { password: string; admin: { email: string; id: string }; students: { email: string; id: string }[] };
}

export function stack(): Stack {
  return JSON.parse(fs.readFileSync(path.join(__dirname, ".state.json"), "utf8"));
}

/** Each test takes its own seeded student so tests never share sessions, rate limits or conversations. */
export function student(n: number) {
  const s = stack();
  return { email: s.seed.students[n - 1].email, id: s.seed.students[n - 1].id, password: s.seed.password };
}

export const admin = () => ({ email: stack().seed.admin.email, password: stack().seed.password });

/** Signs in through the API with the context's cookie jar, as the browser would after the form. */
export async function loginViaApi(context: BrowserContext, email: string, password: string): Promise<void> {
  const { api } = stack();
  const csrf = await (await context.request.get(`${api}/api/auth/csrf`)).json();
  const resp = await context.request.post(`${api}/api/auth/login`, {
    headers: { "X-CSRF-Token": csrf.csrf_token }, data: { email, password },
  });
  expect(resp.ok(), `login as ${email}`).toBeTruthy();
}

export async function apiAs(context: BrowserContext, method: "get" | "post" | "patch" | "delete", url: string, data?: unknown) {
  const { api } = stack();
  const cookies = await context.cookies(api);
  const csrf = cookies.find((c) => c.name === "gx_csrf")?.value ?? "";
  return context.request.fetch(`${api}${url}`, { method, headers: { "X-CSRF-Token": csrf }, data });
}

export async function setTheme(context: BrowserContext, theme: "dark" | "light") {
  await context.addInitScript((t) => window.localStorage.setItem("gx-theme", t), theme);
}

export async function ask(page: Page, question: string) {
  const box = page.getByRole("textbox", { name: "Ask a question" });
  await box.fill(question);
  await box.press("Enter");
}

/** Waits until the latest answer has finished streaming. */
export async function answered(page: Page) {
  await expect(page.getByText("GroundX · grounded in").last()).toBeVisible({ timeout: 30_000 });
}

export async function seriousAxeViolations(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  return results.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id} (${v.impact}): ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`);
}

export async function noHorizontalScroll(page: Page) {
  const [scrollWidth, innerWidth] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(scrollWidth, "document.documentElement.scrollWidth <= innerWidth").toBeLessThanOrEqual(innerWidth);
}
