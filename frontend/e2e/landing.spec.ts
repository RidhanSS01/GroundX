import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { stack } from "./helpers";

const RESULTS = path.resolve(__dirname, "../../eval_results");

/** The newest full run with the retrieval metrics, chosen the way the API chooses it. */
function latestFullRun() {
  const runs = fs.readdirSync(RESULTS).filter((f) => f.endsWith(".json")).map((f) => JSON.parse(fs.readFileSync(path.join(RESULTS, f), "utf8")))
    .filter((d) => d.metrics?.hit_at_5 != null && Array.isArray(d.per_query) && !d.config?.domains_filter);
  const full = Math.max(...runs.map((d) => d.per_query.length));
  return runs.filter((d) => d.per_query.length === full).sort((a, b) => String(a.timestamp).localeCompare(String(b.timestamp))).at(-1);
}

test.describe("landing page", () => {
  test("shows numbers that match the latest eval JSON and real document counts", async ({ browser }) => {
    const run = latestFullRun();
    const m = run.metrics;
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    await page.goto(stack().web);
    const strip = page.getByRole("region", { name: "Measured results" });
    await expect(strip).toContainText(m.hit_at_5.toFixed(3));
    await expect(strip).toContainText(`${m.false_positive_count} / ${m.hard_negative_total}`);
    await expect(strip).toContainText(`${Math.round((m.ood_refused / m.ood_total) * 100)}%`);
    await expect(strip).toContainText(`${run.per_query.length}-question evaluation set`);
    await expect(strip).toContainText(String(run.timestamp).slice(0, 10));
    const dist = m.layer_distribution;
    const fast = dist.intent + dist.anchor, routed = dist.intent + dist.anchor + dist.full_search;
    await expect(strip).toContainText(`${fast} of ${routed}`);

    const api = await (await context.request.get(`${stack().api}/api/public/stats`)).json();
    for (const d of api.domains) await expect(page.getByRole("link", { name: new RegExp(d.display_name) })).toContainText(`${d.doc_count} documents`);
    await expect(page.getByLabel("Example retrieval trace")).toContainText("Example");
    await context.close();
  });

  test("has the SEO basics: title, description, Open Graph, Twitter, icon, robots and a sitemap with library pages", async ({ browser, request }) => {
    const context = await browser.newContext();
    const page = await context.newPage();
    await page.goto(stack().web);
    await expect(page).toHaveTitle("GroundX · Answers you can check");
    const meta = (sel: string) => page.locator(sel).first().getAttribute("content");
    expect(await meta('meta[name="description"]')).toContain("curated knowledge base");
    expect(await meta('meta[property="og:title"]')).toBe("GroundX · Answers you can check");
    expect(await meta('meta[property="og:type"]')).toBe("website");
    expect(await meta('meta[name="twitter:card"]')).toBe("summary_large_image");
    expect(await meta('meta[property="og:image"]')).toContain("opengraph-image");
    expect(await page.locator('link[rel="icon"]').first().getAttribute("href")).toContain("icon");
    await context.close();

    const robots = await (await request.get(`${stack().web}/robots.txt`)).text();
    expect(robots).toContain("Disallow: /admin");
    expect(robots).toContain("Sitemap:");
    const sitemap = await (await request.get(`${stack().web}/sitemap.xml`)).text();
    expect(sitemap).toContain("/library/databases/indexing");
    expect(sitemap).toContain("/library</loc>");
  });

  test("a signed-in visitor is sent on to the app", async ({ browser }) => {
    const { loginViaApi, student } = await import("./helpers");
    const context = await browser.newContext();
    const s = student(2);
    await loginViaApi(context, s.email, s.password);
    const page = await context.newPage();
    await page.goto(stack().web);
    await page.waitForURL("**/chat");
    await context.close();
  });

  test("a library document has its own title and description in the page head", async ({ browser }) => {
    const context = await browser.newContext();
    const page = await context.newPage();
    await page.goto(`${stack().web}/library/databases/indexing`);
    await expect(page).toHaveTitle("Database Indexing · GroundX");
    expect(await page.locator('meta[name="description"]').first().getAttribute("content")).toContain("index");
    expect(await page.locator('meta[property="og:type"]').first().getAttribute("content")).toBe("article");
    await context.close();
  });
});
