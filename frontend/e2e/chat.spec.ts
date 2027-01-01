import { expect, test } from "@playwright/test";
import { answered, apiAs, ask, loginViaApi, stack, student } from "./helpers";

const FIRST = "How does Bellman-Ford handle negative edge weights?";

test.describe("chat", () => {
  test("a guest asks a question and sees the answer with its sources", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    await page.goto(`${stack().web}/chat`);
    await ask(page, FIRST);
    await answered(page);
    await expect(page.getByText("Test model answer for How does Bellman-Ford handle negative edge weights?")).toBeVisible();
    await expect(page.getByRole("button", { name: /Source 1:/ }).first()).toBeVisible();
    const sources = page.getByRole("complementary", { name: "Sources" });
    await expect(sources).toBeVisible();
    await expect(sources.getByText(/dsa\/algorithms\/graph-shortest-path\.md/).first()).toBeVisible();
    await context.close();
  });

  test("sign up in the browser, ask, follow up (rewritten chip), reload keeps the conversation", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    const email = `new-${Date.now().toString(36)}@e2e.test`;
    await page.goto(`${stack().web}/signup`);
    await page.getByLabel("Name").fill("New Person");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill("a long enough password");
    await page.getByRole("button", { name: "Sign up" }).click();
    await page.waitForURL("**/chat");
    await expect(page.getByText("New Person").first()).toBeVisible();

    await ask(page, FIRST);
    await answered(page);
    await page.waitForURL(/\/chat\/[0-9a-f]{32}$/);
    const conversationUrl = page.url();

    await ask(page, "And its space complexity?");
    await expect(page.getByText("rewritten").first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText(/space complexity/).filter({ hasText: "About" }).first()).toBeVisible();
    await expect(page.getByText("GroundX · grounded in").nth(1)).toBeVisible({ timeout: 30_000 });

    await page.reload();
    expect(page.url()).toBe(conversationUrl);
    await expect(page.getByText(FIRST).first()).toBeVisible();
    await expect(page.getByText("And its space complexity?").first()).toBeVisible();
    await expect(page.getByText("rewritten").first()).toBeVisible();
    await expect(page.getByRole("link", { name: /How does Bellman-Ford/ }).first()).toBeVisible();   // in the sidebar
    await context.close();
  });

  test("Stop keeps the text, says the answer was interrupted, and stores it as partial", async ({ browser }) => {
    const { email, password } = student(1);
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(context, email, password);
    const page = await context.newPage();
    await page.goto(`${stack().web}/chat`);
    await ask(page, "Explain the sliding window technique. [[fake:slow]]");
    await expect(page.getByText(/Step 1 of the slow test answer/)).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: "Stop generating" }).click();
    await expect(page.getByText(/Answer interrupted/)).toBeVisible();
    await expect(page.getByText(/Step 1 of the slow test answer/)).toBeVisible();          // the text stays
    await expect(page.getByRole("button", { name: /Retry/ })).toBeVisible();
    await page.waitForURL(/\/chat\/[0-9a-f]{32}$/);
    const id = page.url().split("/").pop();
    await expect.poll(async () => {
      const resp = await apiAs(context, "get", `/api/conversations/${id}`);
      const body = await resp.json();
      return body.messages?.find((m: { role: string }) => m.role === "assistant")?.partial;
    }, { timeout: 15_000 }).toBe(true);
    await context.close();
  });

  test("a model answer with HTML renders as text, and <thought> and odd citation marks are cleaned", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    let dialogs = 0;
    page.on("dialog", async (d) => { dialogs++; await d.dismiss(); });
    await page.goto(`${stack().web}/chat`);

    // Questions must differ from earlier ones: a similar question is served from the response cache, markers and all.
    await ask(page, "What is a min-heap used for? [[fake:xss]]");
    await answered(page);
    const answer = page.locator(".md").last();
    await expect(answer).toContainText("<img src=x onerror=alert(1)>");
    await expect(answer).toContainText("<script>alert(1)</script>");
    expect(await answer.locator("img, script").count()).toBe(0);
    expect(await answer.locator('a[href^="javascript"]').count()).toBe(0);
    await expect(answer).toContainText("click me");

    await ask(page, "How does a B-tree index speed up range queries? [[fake:thought]]");
    await expect(page.getByText("GroundX · grounded in")).toHaveCount(2, { timeout: 30_000 });
    const second = page.locator(".md").last();
    await expect(second).not.toContainText("I should look at the sources");
    await expect(second).not.toContainText("<thought>");
    await expect(second).not.toContainText("【");
    await expect(second.getByRole("button", { name: /Source 1:/ })).toBeVisible();
    await expect(second.getByRole("button", { name: /Source 2:/ })).toBeVisible();
    expect(dialogs).toBe(0);
    await context.close();
  });
});
