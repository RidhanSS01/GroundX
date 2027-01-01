import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { admin, apiAs, loginViaApi, stack } from "./helpers";

async function qdrantReviewed(filename: string): Promise<boolean[]> {
  const { collection } = stack();
  const resp = await fetch(`http://localhost:6333/collections/${collection}/points/scroll`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filter: { must: [{ key: "filename", match: { value: filename } }] }, with_payload: ["reviewed"], limit: 100 }),
  });
  const body = await resp.json();
  return body.result.points.map((p: { payload: { reviewed: boolean } }) => p.payload.reviewed);
}

test.describe("library", () => {
  test("browse, open a document, and 'Ask about this' lands in the chat with the domain set", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    await page.goto(`${stack().web}/library`);
    await expect(page.getByRole("heading", { name: "Library", level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Databases/ })).toContainText("11 documents");
    await page.getByRole("searchbox", { name: /Search documents/ }).fill("b-tree");
    await page.getByRole("link", { name: /Database Indexing/ }).click();
    await page.waitForURL("**/library/databases/indexing");
    await expect(page.getByRole("heading", { name: "Database Indexing", level: 1 })).toBeVisible();
    await expect(page.getByText("unreviewed", { exact: true }).first()).toBeVisible();
    await expect(page.getByRole("navigation", { name: "On this page" })).toBeVisible();

    await page.getByRole("link", { name: "Ask about this" }).click();
    await page.waitForURL("**/chat");
    await expect(page.getByRole("textbox", { name: "Ask a question" })).toHaveValue("Explain Database Indexing");
    await expect(page.getByRole("button", { name: /choose domains/ })).toContainText("Databases");
    expect(new URL(page.url()).search).toBe("");            // the parameters are consumed and removed
    await context.close();
  });

  test("every table-of-contents link points at a heading on the page", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    await page.goto(`${stack().web}/library/databases/indexing`);
    const hrefs = await page.getByRole("navigation", { name: "On this page" }).getByRole("link").evaluateAll((as) => as.map((a) => a.getAttribute("href")!));
    expect(hrefs.length).toBeGreaterThan(5);
    for (const href of hrefs) await expect(page.locator(href)).toHaveCount(1);
    await context.close();
  });

  test("report a problem stores a report an admin can see", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    await page.goto(`${stack().web}/library/caching/eviction-policies`);
    await page.getByRole("button", { name: "Report a problem" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("radio", { name: "It is out of date" }).check();
    await dialog.getByRole("textbox", { name: /Details/ }).fill("The LFU section is missing aging.");
    await dialog.getByRole("button", { name: "Send report" }).click();
    await expect(page.getByText(/Thanks. A reviewer will take a look/)).toBeVisible();

    const adminContext = await browser.newContext();
    await loginViaApi(adminContext, admin().email, admin().password);
    const resp = await apiAs(adminContext, "get", "/api/admin/kb-reports?status=untriaged");
    const items = (await resp.json()).items;
    expect(items.some((r: { topic: string; reason: string; note: string }) => r.topic === "eviction-policies" && r.reason === "outdated" && r.note.includes("aging"))).toBe(true);
    await adminContext.close();
    await context.close();
  });

  test("marking a document reviewed (dev) changes its badge, the flag in Qdrant, the file and kb_version", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(context, admin().email, admin().password);
    const page = await context.newPage();
    const file = "databases/transactions.md";
    const kbVersion = async () => (await (await apiAs(context, "get", "/api/admin/kb")).json()).kb_version as string;

    expect(await qdrantReviewed(file)).not.toContain(true);
    const before = await kbVersion();
    await page.goto(`${stack().web}/library/databases/transactions`);
    await expect(page.getByText("unreviewed", { exact: true }).first()).toBeVisible();
    await page.getByRole("button", { name: "Mark reviewed" }).click();
    await expect(page.getByText(/reviewed [A-Z][a-z]{2} \d{1,2}, \d{4}/).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("button", { name: "Mark unreviewed" })).toBeVisible();

    expect(await qdrantReviewed(file)).toEqual(Array((await qdrantReviewed(file)).length).fill(true));
    expect(await kbVersion()).not.toBe(before);
    const text = fs.readFileSync(path.join(stack().kbDir, file), "utf8");
    expect(text).toMatch(/\nreviewed: true\n/);
    expect(text).toMatch(/\nlast_reviewed: \d{4}-\d{2}-\d{2}\n/);
    const stats = await (await context.request.get(`${stack().api}/api/kb/domains`)).json();
    expect(stats.domains.find((d: { id: string }) => d.id === "databases").reviewed_count).toBe(1);

    await page.getByRole("button", { name: "Mark unreviewed" }).click();
    await expect(page.getByText("unreviewed", { exact: true }).first()).toBeVisible({ timeout: 30_000 });
    expect(await kbVersion()).toBe(before);                        // back to the same text and flags
    await context.close();
  });

  test("the review toggle is not offered to ordinary readers", async ({ browser }) => {
    const context = await browser.newContext();
    const page = await context.newPage();
    await page.goto(`${stack().web}/library/databases/transactions`);
    await expect(page.getByRole("heading", { name: /Transactions/, level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: /Mark (un)?reviewed/ })).toHaveCount(0);
    await context.close();
  });
});
